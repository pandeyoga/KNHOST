/** OngkirRinci (G4-A) — satu catatan ongkir: siapa penanggungnya, bukti, dokumen bayarnya, dan tagihan ke pelanggan. */
import { useCallback, useEffect, useState } from "react";
import Button from "../../../components/Button";
import CashAccountField, { cashAccountBlocked } from "../../../components/CashAccountField";
import { askReason } from "../../../services/confirmService";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatCurrency } from "../../../utils/formatters";
import Obrolan from "../../kerja/Obrolan";
import { DokumenStatus, LampiranBagian, PE_STATUS, opsiKategori, useKategori } from "../../pettycash/kasKecilDokumenParts";
import { aksiOngkir, isianTagihan, satuOngkir, tanggal, urlOngkir } from "./rencanaApi";

const NAMA_DOKUMEN = { tagihan: "Tagihan ekspedisi", kas: "Kas kecil" };
const TAGIHAN = { draft: "Draf", pending_approval: "Menunggu persetujuan", posted: "Belum dibayar", partially_paid: "Dibayar sebagian", paid: "Lunas" };
const LencanaDokumen = ({ dok }) => (dok.jenis === "kas" ? <DokumenStatus status={dok.status} map={PE_STATUS} /> : <StatusBadge status={dok.status} label={TAGIHAN[dok.status]} />);

/** Kirim formulir kecil: galatnya tampil di formulir itu, berhasil → tutup. */
function useKirim(kirim, onSelesai) {
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  const jalan = async (isi) => {
    setSibuk(true); setGalat("");
    try { onSelesai(await kirim(isi)); } catch (e) { setGalat(apiErrorText(e, "Belum tersimpan. Coba lagi.")); setSibuk(false); }
  };
  return { busy: sibuk, error: galat, jalan, setGalat };
}

function FormTagihan({ d, onClose, onSelesai }) {
  const [meta, setMeta] = useState(null);
  const [f, setF] = useState({ supplier_id: d.supplier_id || "", expense_account_code: "", nomor_tagihan: d.nomor_tagihan || "", jatuh_tempo: "" });
  const k = useKirim((isi) => aksiOngkir(d.id, "tagihan-ekspedisi", isi), onSelesai);
  const { setGalat } = k;
  useEffect(() => { let hidup = true; isianTagihan(d.entity_id).then((m) => { if (hidup) setMeta(m); })
    .catch((e) => { if (hidup) setGalat(apiErrorText(e, "Daftar pemasok belum bisa dimuat.")); }); return () => { hidup = false; }; }, [d.entity_id, setGalat]);
  const isi = (n) => (v) => setF((s) => ({ ...s, [n]: v?.target ? v.target.value : v }));
  return (
    <FormModal open onClose={onClose} title="Buat tagihan ekspedisi" subtitle={`${formatCurrency(d.amount)} · ${d.entity_name}`} testId="ongkir-tagihan" busy={k.busy} error={k.error}
      submitLabel="Simpan draf tagihan" submitDisabled={!meta?.aktif || !f.supplier_id} onSubmit={() => k.jalan(f)}>
      <div className="grid gap-3 sm:grid-cols-2">
        {meta && !meta.aktif && <p className="text-fs-13 text-kn-warning-text sm:col-span-2" data-testid="ongkir-tagihan-mati">Tagihan biaya belum dipakai di {d.entity_name}. Nyalakan di Pengaturan, atau bayar dari kas kecil.</p>}
        <label className="block"><span className="field-label">Pemasok *</span>
          <KNSelect className="field" value={f.supplier_id} onValueChange={isi("supplier_id")} placeholder="Pilih pemasok" data-testid="ongkir-pemasok"
            unknownLabel={() => "Bukan pemasok non-produk"} options={(meta?.pemasok || []).map((s) => ({ value: s.id, label: s.name }))} /></label>
        <label className="block"><span className="field-label">Akun beban</span>
          <KNSelect className="field" value={f.expense_account_code} onValueChange={isi("expense_account_code")} data-testid="ongkir-akun"
            options={[{ value: "", label: "Sesuai pemetaan akun ongkir" }, ...(meta?.akun_beban || []).map((a) => ({ value: a.code, label: `${a.code} ${a.name}` }))]} /></label>
        <label className="block"><span className="field-label">Nomor tagihan ekspedisi</span><input className="field" value={f.nomor_tagihan} maxLength={60} onChange={isi("nomor_tagihan")} /></label>
        <label className="block"><span className="field-label">Jatuh tempo</span><KNDatePicker value={f.jatuh_tempo} onChange={isi("jatuh_tempo")} placeholder="Ikut termin pemasok" /></label>
        <p className="text-fs-12 text-kn-text-2 sm:col-span-2">Hutangnya baru tercatat sesudah tagihan ini disetujui bagian keuangan.</p>
      </div>
    </FormModal>
  );
}

function FormKas({ d, onClose, onSelesai }) {
  const [akun, setAkun] = useState("");
  const [keadaan, setKeadaan] = useState("memuat");
  const [kategori, setKategori] = useState("");
  const kat = useKategori(true, d.entity_id);
  const k = useKirim((isi) => aksiOngkir(d.id, "kas-kecil", isi), onSelesai);
  return (
    <FormModal open onClose={onClose} title="Bayar dari kas kecil" subtitle={`${formatCurrency(d.amount)} · ${d.entity_name}`} testId="ongkir-kas" busy={k.busy} error={k.error || kat.error}
      submitLabel="Simpan draf pengeluaran" submitDisabled={cashAccountBlocked(keadaan, akun) || !kategori} onSubmit={() => k.jalan({ account_id: akun, category: kategori })}>
      <div className="grid gap-3 sm:grid-cols-2">
        <CashAccountField entityId={d.entity_id} cashType="kas_kecil" value={akun} onChange={setAkun} onState={setKeadaan} label="Rekening kas kecil" testId="ongkir-kas-rekening" />
        <label className="block"><span className="field-label">Kategori *</span>
          <KNSelect className="field" value={kategori} onValueChange={setKategori} options={opsiKategori(kat.items)} placeholder="Pilih kategori" data-testid="ongkir-kas-kategori" /></label>
        <p className="text-fs-12 text-kn-text-2 sm:col-span-2">Kasnya baru keluar saat draf ini dicatat di layar Kas Kecil.</p>
      </div>
    </FormModal>
  );
}

function FormTagih({ d, baris, onClose, onSelesai }) {
  const [amount, setAmount] = useState(baris.amount);
  const [r, setR] = useState(null);
  const k = useKirim((isi) => aksiOngkir(d.id, "tagih", isi), onSelesai);
  const { setGalat } = k;
  useEffect(() => {
    let hidup = true;
    setR(null);
    const t = setTimeout(() => aksiOngkir(d.id, "tagih/rancang", { baris_id: baris.id, amount: Number(amount) || 0 }).then((x) => { if (hidup) { setR(x); setGalat(""); } })
      .catch((e) => { if (hidup) setGalat(apiErrorText(e, "Tagihan belum bisa dihitung.")); }), 300);
    return () => { hidup = false; clearTimeout(t); };
  }, [d.id, baris.id, amount, setGalat]);
  return (
    <FormModal open onClose={onClose} title={`Tagihkan ongkir ke ${baris.customer_name}`} subtitle={`${baris.order_number} · ${baris.shipment_nos.join(", ")}`} testId="ongkir-tagih" busy={k.busy} error={k.error}
      submitLabel={r ? `Tagihkan ${formatCurrency(r.gross)}` : "Tagihkan"} submitDisabled={!r || !(r.net > 0)} onSubmit={() => k.jalan({ baris_id: baris.id, amount: Number(amount) || 0 })}>
      <div className="grid gap-3">
        <label className="block sm:max-w-[220px]"><span className="field-label">Ongkir yang ditagih</span><MoneyInput value={amount} onChange={setAmount} testId="ongkir-tagih-nominal" /></label>
        {r && <p className="text-fs-13 text-kn-text" data-testid="ongkir-tagih-cara">{r.ppn > 0 ? `Ditambah PPN ${formatCurrency(r.ppn)}. ` : ""}
          {r.di_faktur ? `Masuk sebagai baris di faktur ${baris.order_number}.` : `${r.sebab_nota}, jadi ongkirnya menjadi nota tersendiri.`}</p>}
      </div>
    </FormModal>
  );
}

function KirimanOngkir({ d, x, boleh, onTagih, onBatal, onLanjut }) {
  const menunggu = x.ditanggung === "pelanggan" && !x.nota && d.status === "dicatat" && x.amount > 0;
  return (
    <li className="grid gap-1 border-t border-kn-divider py-3 first:border-t-0 first:pt-0" data-testid={`ongkir-rinci-${x.order_number}`}>
      <p className="flex flex-wrap items-baseline justify-between gap-2 text-fs-14 text-kn-text"><b className="font-medium">{x.customer_name}</b><span className="tabular-nums">{formatCurrency(x.amount)}</span></p>
      <p className="text-fs-12 text-kn-text-2">{[x.order_number, x.shipment_nos.join(", "), x.gagal && "Gagal kirim", x.ditanggung === "pelanggan" ? "Ditanggung pelanggan" : "Ditanggung perusahaan"].filter(Boolean).join(" · ")}</p>
      {x.nota && (
        <p className="flex flex-wrap items-center gap-2 text-fs-13 text-kn-text">
          <span>{x.nota.di_faktur ? "Masuk faktur pesanan" : "Nota tersendiri"} · {x.nota.number} · {formatCurrency(x.nota.net + x.nota.ppn)}</span>
          {boleh && x.nota.belum_tuntas !== "batal" && <Button kecil jenis="teks" onClick={() => onBatal(x)} testId={`ongkir-tagih-batal-${x.order_number}`}>Batalkan tagihan</Button>}</p>)}
      {x.nota?.belum_tuntas && (
        <p className="flex flex-wrap items-center gap-2 text-fs-13 text-kn-warning-text" role="status">
          <span>{x.nota.belum_tuntas === "batal" ? "Pembatalannya belum selesai dicatat." : "Tagihannya belum selesai dicatat."}</span>
          {boleh && <Button kecil onClick={() => onLanjut(x)} testId={`ongkir-lanjut-${x.order_number}`}>Selesaikan</Button>}</p>)}
      {menunggu && x.pesanan_batal && <p className="text-fs-12 text-kn-text-2" data-testid={`ongkir-pesanan-batal-${x.order_number}`}>Pesanannya dibatalkan, jadi ongkirnya menjadi biaya kita.</p>}
      {menunggu && !x.pesanan_batal && (d.tagih_aktif
        ? boleh && <Button kecil className="justify-self-start" onClick={() => onTagih(x)} testId={`ongkir-tagihkan-${x.order_number}`}>Tagihkan ke pelanggan</Button>
        : <p className="text-fs-12 text-kn-text-2" data-testid="ongkir-tagih-mati">Penagihan ongkir belum dinyalakan untuk {d.entity_name}.</p>)}
    </li>
  );
}

export default function OngkirRinci({ id, currentUser, onClose, onChanged }) {
  const [d, setD] = useState(null);
  const [galat, setGalat] = useState("");
  const [form, setForm] = useState(null);
  const muat = useCallback(async () => {
    try { setD(await satuOngkir(id)); setGalat(""); } catch (e) { setGalat(apiErrorText(e, "Catatan ongkir belum bisa dimuat.")); }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);
  const izin = currentUser?.permissions || {};
  const [atur, bisaTagihan, bisaKas, bisaTagih] = [["logistics", "manage"], ["expense_bill", "create"], ["petty_expense", "create"], ["finance_amendment", "review_credit_note"]].map(([m, a]) => can(izin, m, a));
  const selesai = (kabar) => (baru) => { setForm(null); setD(baru); setGalat(""); notifySuccess(kabar); onChanged?.(); };
  const denganAlasan = async (tanya, aksi, isi, kabar) => {
    const alasan = await askReason({ danger: true, ...tanya });
    if (!alasan) return;
    try { selesai(kabar)(await aksiOngkir(id, aksi, { ...isi, alasan })); } catch (e) { setGalat(apiErrorText(e, "Belum berhasil dibatalkan.")); }
  };
  const lanjut = async (b) => {      // server terhenti di tengah: langkah yang sama diteruskan dengan alasan semula
    const batal = b.nota.belum_tuntas === "batal";
    try { selesai(batal ? `${b.nota.number} dibatalkan.` : "Ongkir ditagihkan ke pelanggan.")(await aksiOngkir(id, batal ? "tagih/batal" : "tagih", { baris_id: b.id, ...(batal ? { alasan: b.nota.batal.alasan } : {}) })); }
    catch (e) { setGalat(apiErrorText(e, "Belum berhasil diselesaikan.")); }
  };
  const hidup = d?.status === "dicatat";
  const ekspedisi = d?.mode === "expedition";
  const tombol = [bisaTagihan && ["tagihan", "Buat tagihan ekspedisi"], bisaKas && ["kas", "Bayar dari kas kecil"]].filter(Boolean);
  if (!ekspedisi) tombol.reverse();
  return (
    <DetailPopup open onClose={onClose} title={d ? `Ongkir ${d.sumber.number}` : "Ongkir"} testId="ongkir-rinci" subtitle={d ? [d.entity_name, tanggal(d.tanggal), d.pengangkut].filter(Boolean).join(" · ") : ""}
      badges={d && d.status === "batal" ? <StatusBadge domain="ongkir" status={d.status} /> : null}
      actions={hidup && atur ? <RowMenu label="Aksi lain ongkir" testId="ongkir-menu" items={[{ key: "batal", label: "Batalkan catatan ongkir", bahaya: true, testId: "ongkir-batal",
        onClick: () => denganAlasan({ title: `Batalkan catatan ongkir ${d.sumber.number}?`, confirmLabel: "Batalkan catatan" }, "batal", {}, "Catatan ongkir dibatalkan.") }]} /> : null}
      footer={d?.perlu_dokumen && tombol.length ? tombol.map(([k, label], i) => <Button key={k} jenis={i === 0 ? "utama" : undefined} onClick={() => setForm({ jenis: k })} testId={`ongkir-buat-${k}`}>{label}</Button>) : null}>
      {galat && <ErrorNotice message={galat} onRetry={d ? undefined : muat} testId="ongkir-rinci-galat" />}
      {d && (
        <div className="grid gap-4">
          <p className="text-fs-20 font-semibold tabular-nums text-kn-text" data-testid="ongkir-jumlah">{formatCurrency(d.amount)}</p>
          {(d.nomor_tagihan || d.catatan || d.alasan_batal) && <p className="text-fs-13 text-kn-text">{[d.nomor_tagihan && `Nomor tagihan ${d.nomor_tagihan}`, d.catatan, d.alasan_batal && `Dibatalkan: ${d.alasan_batal}`].filter(Boolean).join(" · ")}</p>}
          <p className="flex flex-wrap items-center gap-2 text-fs-13 text-kn-text" data-testid="ongkir-dokumen">
            {d.dokumen_aktif ? <><span>{NAMA_DOKUMEN[d.dokumen_aktif.jenis]} {d.dokumen_aktif.number}</span><LencanaDokumen dok={d.dokumen_aktif} /></>
              : hidup && "Pembayarannya ke pengangkut belum dicatat."}</p>
          <ul className="grid">{d.rincian.map((x) => <KirimanOngkir key={x.id} d={d} x={x} boleh={bisaTagih} onTagih={(b) => setForm({ jenis: "tagih", baris: b })} onLanjut={lanjut}
            onBatal={(b) => denganAlasan({ title: `Batalkan tagihan ongkir ${b.nota.number}?`, description: `Tagihan ${b.customer_name} berkurang ${formatCurrency(b.nota.net + b.nota.ppn)}.`,
              confirmLabel: "Batalkan tagihan" }, "tagih/batal", { baris_id: b.id }, `${b.nota.number} dibatalkan.`)} />)}</ul>
          <section className="border-t border-kn-divider pt-3"><LampiranBagian dasar={urlOngkir(d.id)} lampiran={d.bukti} bolehUbah={hidup && atur} bolehHapus={false} onChanged={muat} testId="ongkir-bukti" /></section>
          <Obrolan tipe="biaya_kirim" id={d.id} judul="Obrolan ongkir ini" />
        </div>)}
      {form?.jenis === "tagihan" && <FormTagihan d={d} onClose={() => setForm(null)} onSelesai={selesai("Draf tagihan ekspedisi tersimpan.")} />}
      {form?.jenis === "kas" && <FormKas d={d} onClose={() => setForm(null)} onSelesai={selesai("Draf pengeluaran kas kecil tersimpan.")} />}
      {form?.jenis === "tagih" && <FormTagih d={d} baris={form.baris} onClose={() => setForm(null)} onSelesai={selesai("Ongkir ditagihkan ke pelanggan.")} />}
    </DetailPopup>
  );
}
