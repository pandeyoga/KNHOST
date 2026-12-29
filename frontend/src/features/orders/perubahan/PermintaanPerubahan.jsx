/**
 * PermintaanPerubahan (G6-B, keputusan pemilik 6) — SATU jendela untuk mengubah pesanan, di komputer dan HP.
 *
 * Barang, warna, jumlah, alamat, tanggal, dan cara kirim boleh diajukan selama barangnya belum disiapkan gudang, dinilai per barang dan
 * per kiriman (PP-27). Yang mengubah nilai menunggu persetujuan; yang tidak, langsung berlaku. Semua sudah keluar gudang → sebab +
 * saran, dan hanya harga serta diskon yang masih bisa dikoreksi. Menggantikan dua layar lama (ubah pesanan Admin Sales & usul koreksi angka).
 *
 * Dampak dihitung server (`change-preview`); tombol kirim mati sampai dampaknya terhitung untuk isian yang sedang tampil.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { CheckCircle2, Clock3, PencilLine } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import BarisPesananUbah from "./BarisPesananUbah";
import BuktiUnggah from "./BuktiUnggah";
import DampakPerubahan from "./DampakPerubahan";
import { kepalaBerubah, PajakUbah, PembayaranUbah, PengirimanUbah, useTempatPesananUbah } from "./PengirimanUbah";
import { adaPerubahan, ajukanPerubahan, daftarNama, konteksPerubahan, perluPenyetujuVersi, pesananBerubah, pratinjauPerubahan, susunPermintaan, tarikPermintaan, unggahBukti } from "./perubahanApi";

const JUDUL = "Permintaan perubahan";

function Pemberitahuan({ children, testId, saran = [] }) {
  return (
    <div className="notice-bar warning" data-testid={testId}>
      <div className="min-w-0 text-fs-13">
        <p>{children}</p>
        {saran.map((s) => <p key={s.code} className="mt-1"><b>{s.label}:</b> {s.text}</p>)}
      </div>
    </div>
  );
}

/** VP-3 — versi warna diganti atau dicampur: siapa di toko yang setuju. Dampaknya dihitung sesudah namanya diisi. */
function PenyetujuVersi({ pesan, bisa, value, onChange }) {
  return (
    <div className="notice-bar warning my-2" data-testid="ubah-versi">
      <div className="min-w-0 flex-1 text-fs-13">
        {pesan && <p>{pesan}</p>}
        {bisa && <label className="mt-2 block sm:max-w-sm"><span className="field-label">Nama orang toko yang setuju *</span>
          <input className="field w-full" data-testid="ubah-versi-penyetuju" value={value} onChange={(e) => onChange(e.target.value)} /></label>}
      </div>
    </div>
  );
}

/** Sesudah terkirim: sudah berlaku, atau menunggu siapa. Bukti yang gagal diunggah bisa diulang di sini. */
function Hasil({ amd, gagal, onUlang, sibuk, onClose, testId }) {
  const tunggu = amd.status === "pending_approval";
  return (
    <FormModal open onClose={onClose} testId={testId} icon={tunggu ? Clock3 : CheckCircle2} size="md" title={`${JUDUL} ${amd.number}`} subtitle={amd.doc_number}
      dirty={gagal.length > 0} footer={({ tutup }) => <div className="kn-modal-actions"><Button jenis="utama" onClick={tutup} testId="ubah-selesai">Selesai</Button></div>}>
      <p className="text-fs-14 text-kn-text" data-testid="ubah-hasil">
        {tunggu ? `Terkirim. Pesanan belum berubah sampai disetujui ${daftarNama(amd.approvers) || "Manajer"}.` : "Perubahan sudah berlaku di pesanan."}
      </p>
      {amd.warning && <Pemberitahuan testId="ubah-hasil-peringatan">{amd.warning}</Pemberitahuan>}
      {gagal.length > 0 && <div className="mt-3"><ErrorNotice testId="ubah-bukti-gagal" message={`Bukti belum terunggah: ${gagal.map((f) => f.name).join(", ")}.`} onRetry={sibuk ? undefined : onUlang} /></div>}
      <div className="mt-3"><DampakPerubahan data={amd} testId="ubah-hasil-dampak" /></div>
    </FormModal>
  );
}

export default function PermintaanPerubahan({ order: asal, onClose, onDone, testId = "ubah-pesanan" }) {
  const [konteks, setKonteks] = useState(null);
  const [galatMuat, setGalatMuat] = useState(null);
  const [pelanggan, setPelanggan] = useState(null);
  const [termin, setTermin] = useState([]);
  const [isian, setIsian] = useState({});
  const [baris, setBaris] = useState({});
  const [tambah, setTambah] = useState([]);
  const [diskonPesanan, setDiskonPesanan] = useState(undefined);
  const [rollKotaLain, setRollKotaLain] = useState("");
  const [alasan, setAlasan] = useState("");
  const [catatan, setCatatan] = useState("");
  const [berkas, setBerkas] = useState([]);
  const [penyetuju, setPenyetuju] = useState("");   // VP-3 — orang toko yang setuju versi warnanya diganti atau dicampur
  const [hitungan, setHitungan] = useState({ kunci: "", data: null, galat: null });
  const [galat, setGalat] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const [hasil, setHasil] = useState(null);
  const [gagal, setGagal] = useState([]);
  const niat = useIntentKey("ubah");
  const hidup = useRef(true);
  useEffect(() => { hidup.current = true; return () => { hidup.current = false; }; }, []);

  // isi pesanan diambil bersama penandanya (`version`), bukan dari daftar yang mungkin sudah lama terbuka
  const order = useMemo(() => ({ ...asal, ...(konteks?.order || {}) }), [asal, konteks]);
  const muat = useCallback(() => {
    setGalatMuat(null); setGalat("");
    konteksPerubahan(asal.id).then((k) => { if (hidup.current) { setKonteks(k); setPelanggan(k.customer || null); } })
      .catch((e) => { if (hidup.current) setGalatMuat(e); });
  }, [asal.id]);
  useEffect(() => { muat(); }, [muat]);
  const bolehTermin = Boolean(konteks?.can?.terms) && konteks?.mode === "semua";
  useEffect(() => {
    if (!bolehTermin) return;
    axios.get(`${API}/payment-terms`).then((r) => { if (hidup.current) setTermin(Array.isArray(r.data) ? r.data : []); }).catch(() => {});
  }, [bolehTermin]);

  const hargaSaja = konteks?.mode === "harga_saja";
  const disiapkan = Boolean(konteks?.prepared);   // PP-27 — alamat, tanggal, termin, dan pajaknya tidak lagi diubah di sini
  const tempat = useTempatPesananUbah(order, isian.fulfillment_site_id ?? order.fulfillment_site_id ?? "");
  const permintaan = useMemo(() => susunPermintaan({
    order, versi: konteks?.version, baris, tambah, kiriman: konteks?.kiriman, diskonPesanan, rollKotaLain, alasan, catatan, penyetuju,
    header: hargaSaja || !pelanggan || disiapkan ? {} : kepalaBerubah(order, isian, tempat.siteId, pelanggan),
  }), [order, konteks?.version, konteks?.kiriman, disiapkan, baris, tambah, diskonPesanan, rollKotaLain, alasan, catatan, penyetuju, hargaSaja, pelanggan, isian, tempat.siteId]);
  const berubah = Boolean(konteks) && adaPerubahan(permintaan);
  // catatan & alasan tidak mengubah hitungan: mengetik catatan tidak memanggil server
  const kunci = useMemo(() => JSON.stringify({ ...permintaan, note: "", reason_code: "" }), [permintaan]);

  useEffect(() => {
    if (!berubah || hasil) return undefined;
    let batal = false;
    const t = setTimeout(() => {
      pratinjauPerubahan(order.id, JSON.parse(kunci))
        .then((data) => { if (!batal) setHitungan({ kunci, data, galat: null }); })
        .catch((e) => { if (!batal) setHitungan({ kunci, data: null, galat: e }); });
    }, 450);
    return () => { batal = true; clearTimeout(t); };
  }, [berubah, kunci, order.id, hasil]);

  const segar = hitungan.kunci === kunci;
  const dampak = berubah && segar ? hitungan.data : null;
  const siap = Boolean(dampak) && !dampak.pending && !sibuk;
  const perluToko = segar && perluPenyetujuVersi(hitungan.galat);

  async function kirimBukti(id, daftar) {
    const sisa = [];
    let bukti = null;
    for (const f of daftar) {
      try { bukti = await unggahBukti(id, f); } catch (_) { sisa.push(f); }   // eslint-disable-line no-await-in-loop
    }
    setGagal(sisa);
    return bukti;
  }

  async function simpan() {
    if (!siap) return;
    setSibuk(true); setGalat("");
    try {
      const amd = await niat.send(permintaan, (k) => ajukanPerubahan(order.id, permintaan, k));
      await kirimBukti(amd.id, berkas);
      setHasil(amd);
      onDone?.(amd);
    } catch (e) {
      // kalah cepat dari orang lain: sebabnya tampil di bagian dampak bersama tombol muat ulang, isian tetap ada
      if (pesananBerubah(e)) setHitungan({ kunci, data: null, galat: e });
      else setGalat(apiErrorText(e, "Permintaan belum terkirim. Coba lagi."));
    } finally { setSibuk(false); }
  }

  async function tarik() {
    setSibuk(true); setGalat("");
    try { await tarikPermintaan(konteks.pending.id); onDone?.(null); muat(); } catch (e) { setGalat(apiErrorText(e, "Permintaan belum ditarik. Coba lagi.")); } finally { setSibuk(false); }
  }

  if (hasil) {
    return <Hasil amd={hasil} gagal={gagal} sibuk={sibuk} testId={testId} onClose={() => onClose?.(true)}
      onUlang={async () => { setSibuk(true); try { await kirimBukti(hasil.id, gagal); } finally { setSibuk(false); } }} />;
  }

  const tertutup = konteks?.mode === "tertutup";
  const satuTombol = (label) => ({ tutup }) => <div className="kn-modal-actions"><Button onClick={tutup} testId="ubah-tutup">{label}</Button></div>;
  const label = !dampak ? "Kirim permintaan" : dampak.requires_approval ? "Minta persetujuan" : "Simpan perubahan";
  return (
    <FormModal open onClose={() => onClose?.(false)} testId={testId} icon={PencilLine} size="lg" title={JUDUL} subtitle={`${order.number}, ${order.customer_name || ""}`}
      busy={sibuk} error={galat} dirty={berubah || berkas.length > 0 || Boolean(catatan.trim())}
      footer={!konteks || tertutup ? satuTombol("Tutup") : ({ tutup }) => (
        <div className="kn-modal-actions">
          <Button onClick={tutup} disabled={sibuk} testId="ubah-batal">Batal</Button>
          <Button jenis="utama" sibuk={sibuk} disabled={!siap} onClick={simpan} testId="ubah-kirim">{label}</Button>
        </div>)}>
      {galatMuat && <ErrorNotice message={galatMuat} onRetry={muat} testId="ubah-galat-muat" />}
      {!konteks && !galatMuat && <LoadingLine />}
      {konteks && (
        <div className="space-y-4">
          {konteks.blocked && <Pemberitahuan testId="ubah-terkunci" saran={konteks.blocked.suggestions}>
            {konteks.blocked.message}{hargaSaja ? " Harga dan diskon masih bisa dikoreksi di bawah." : ""}</Pemberitahuan>}
          {!konteks.blocked && konteks.pending && <Pemberitahuan testId="ubah-menunggu">
            Permintaan {konteks.pending.number} dari {konteks.pending.proposed_by} masih menunggu persetujuan. Sampai diputus, {disiapkan ? "perubahan lain belum bisa diajukan" : "hanya alamat, tanggal, cara kirim, dan catatan yang bisa diubah"}.
            {konteks.pending.can_withdraw && <Button kecil className="ml-2" disabled={sibuk} onClick={tarik} testId="ubah-tarik">Tarik permintaan saya</Button>}</Pemberitahuan>}
          {!konteks.blocked && disiapkan && <p className="notice-bar info" data-testid="ubah-sebagian-disiapkan"><span>Gudang sudah mulai menyiapkan pesanan ini. Barang yang belum disiapkan masih bisa
            diubah di sini; alamat dan tanggal kirimnya diubah bagian logistik.</span></p>}
          {!konteks.blocked && konteks.value_locked_reason && <Pemberitahuan testId="ubah-nilai-terkunci">{konteks.value_locked_reason}</Pemberitahuan>}
          {!tertutup && (<>
            <BarisPesananUbah items={order.items || []} varian={konteks.variants} kiriman={konteks.kiriman} rolls={konteks.rolls} baris={baris} setBaris={setBaris} tambah={tambah} setTambah={setTambah}
              can={konteks.can} hargaSaja={hargaSaja} />
            {konteks.can.order_discount && (
              <label className="block sm:max-w-[200px]"><span className="field-label">Diskon pesanan</span>
                <DecimalInput data-testid="ubah-diskon-pesanan" suffix="%" value={diskonPesanan ?? (order.order_discount_percent || 0)} onChange={setDiskonPesanan} /></label>)}
            {!hargaSaja && !disiapkan && pelanggan && <PengirimanUbah order={order} isian={isian} setIsian={setIsian} pelanggan={pelanggan} setPelanggan={setPelanggan} tempat={tempat} />}
            {bolehTermin && !disiapkan && <PembayaranUbah order={order} isian={isian} setIsian={setIsian} konteks={konteks} termin={termin} />}
            {!hargaSaja && !disiapkan && konteks.can.tax && <PajakUbah order={order} isian={isian} setIsian={setIsian} faktur={konteks.invoice?.number} />}
            <section aria-labelledby="ubah-alasan-judul">
              <h4 id="ubah-alasan-judul" className="mb-2 text-fs-14 font-semibold text-kn-text">Alasan dan bukti</h4>
              <div className="grid gap-3 sm:grid-cols-2">
                <label className="block"><span className="field-label">Alasan</span>
                  <KNSelect className="field" data-testid="ubah-alasan" value={alasan} onValueChange={setAlasan}
                    options={[{ value: "", label: "Terisi sendiri dari jenis perubahan" }, ...(konteks.reasons || []).map((r) => ({ value: r.code, label: r.label }))]} /></label>
                <BuktiUnggah berkas={berkas} setBerkas={setBerkas} disabled={sibuk} />
                <label className="block sm:col-span-2"><span className="field-label">Catatan untuk penyetuju dan sales</span>
                  <textarea className="textarea" rows={2} data-testid="ubah-catatan" value={catatan} onChange={(e) => setCatatan(e.target.value)} /></label>
              </div>
            </section>
            <section data-testid="ubah-dampak-bagian" aria-labelledby="ubah-dampak-judul" aria-live="polite">
              <h4 id="ubah-dampak-judul" className="text-fs-14 font-semibold text-kn-text">Dampak perubahan</h4>
              {(penyetuju || perluToko) && <PenyetujuVersi pesan={perluToko?.message} bisa={!perluToko || perluToko.can_record} value={penyetuju} onChange={setPenyetuju} />}
              {!berubah ? <p className="py-2 text-fs-13 text-kn-text-2" data-testid="ubah-belum-ada">Belum ada yang diubah.</p>
                : !segar ? <LoadingLine text="Menghitung dampak…" />
                  : perluToko ? null : hitungan.galat ? <div className="py-2"><ErrorNotice message={hitungan.galat} testId="ubah-galat-dampak"
                    {...(pesananBerubah(hitungan.galat) ? { onAction: muat, actionLabel: "Muat ulang" } : {})} /></div>
                    : <DampakPerubahan data={dampak} onPilihKota={setRollKotaLain} testId="ubah-dampak" />}
            </section></>)}
        </div>)}
    </FormModal>
  );
}
