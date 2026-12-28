/**
 * PerjalananRinci (G4-A) — satu perjalanan: kiriman yang dibawa, surat jalannya, foto muat, dan SATU langkah berikutnya
 * (terbitkan surat jalan → foto muat → berangkat). Yang menghalangi disebut beserta jalan keluarnya: kiriman tanpa barang bisa
 * dikeluarkan, muatan yang kurang disebut rollnya, dan yang gagal kirim bisa dibawa truk lain atau dikembalikan ke gudang.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Camera } from "lucide-react";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import { PosisiSel } from "../../../components/PosisiRetur";
import RowMenu from "../../../components/RowMenu";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { askConfirm, askReason } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { API } from "../../../services/apiClient";
import DocumentActionsBar from "../../documents/DocumentActionsBar";
import Obrolan from "../../kerja/Obrolan";
import DeliveryPhoto from "../DeliveryPhoto";
import DaftarAmbil, { KesiapanKiriman } from "./DaftarAmbil";
import OngkirForm from "./OngkirForm";
import PerjalananForm from "./PerjalananForm";
import { berangkatDenganTanya, KurangMuat } from "./berangkat";
import IsiTruk from "../../wms/muat/IsiTruk";
import { lihatMuat, panjangRoll } from "../../wms/muat/muatTruk";
import { barangTeks, batalkanPerjalanan, batalkanSJ, cekSiap, isiPerjalanan, satuPerjalanan, siapTerbit, simpanPerjalanan, tanggal, terbitkanSJ, unggahFoto } from "./rencanaApi";
import { formatQty } from "../../../utils/formatters";

/** Gagal di truk ini dan belum diteruskan: barangnya masih di sopir atau sudah dibawa kembali. */
const menungguUlang = (m) => m.hasil?.keadaan === "gagal" && !m.hasil.lanjutan;

/** Roll satu kiriman yang akan tertulis di surat jalan truk ini, per gudang. Gudang mengubahnya lewat Pilih roll. */
function RollMuatan({ m, bolehPilih, onPilih }) {
  if (!m.isi_truk?.length) return null;
  return (
    <div className="grid gap-1 rounded-lg bg-kn-neutral-soft p-2.5 text-fs-13" data-testid={`rinci-roll-${m.urut}`}>
      {m.isi_truk.map((g) => (
        <div key={g.warehouse_id} className="flex flex-wrap items-center justify-between gap-2" data-sumber={g.sumber}>
          <span className="min-w-0">{g.rolls.length ? <><b>{g.sumber === "terhenti" ? `Surat jalan ${g.rolls.length} roll dari ${g.gudang} terhenti, terbitkan lagi untuk menyelesaikannya` : `${g.rolls.length} roll siap naik dari ${g.gudang}`}</b>, {panjangRoll(g.rolls)}
            <span className="block break-words text-fs-12 text-kn-text-2">{g.rolls.slice(0, 12).map((r) => r.roll_no).join(", ")}{g.rolls.length > 12 ? `, dan ${g.rolls.length - 12} lagi` : ""}</span></>
            : <span className="text-kn-warning-text">{g.gudang} belum memilih roll untuk truk ini, dari {g.calon} roll yang sudah diambil.</span>}</span>
          {bolehPilih && g.sumber !== "terhenti" && <Button kecil jenis="teks" testId={`rinci-pilih-roll-${m.urut}`} onClick={() => onPilih(m, g)}>{g.rolls.length ? "Ubah roll" : "Pilih roll"}</Button>}
        </div>))}
    </div>
  );
}

/** Jendela memilih roll satu truk dari rincian perjalanannya. */
function PilihRoll({ m, g, p, user, onClose, onBerubah }) {
  const [st, setSt] = useState(null);
  const [galat, setGalat] = useState("");
  const lingkup = { warehouse_id: g.warehouse_id, rencana_id: m.rencana_id, perjalanan_id: p.id };
  const muat = async () => { try { setSt(await lihatMuat(m.order_id, lingkup)); setGalat(""); } catch (e) { setGalat(apiErrorText(e, "Daftar rollnya belum bisa dimuat.")); } };
  useEffect(() => { muat(); }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  return (
    <DetailPopup open onClose={onClose} title={`Roll ${m.order_number}`} subtitle={[p.number, g.gudang].join(" · ")} testId="pilih-roll-truk">
      {galat && <ErrorNotice message={galat} onRetry={muat} testId="pilih-roll-galat" />}
      {st && <IsiTruk st={{ ...st, truk: (st.truk || []).filter((t) => t.perjalanan_id === p.id) }} orderId={m.order_id} lingkup={lingkup} user={user} onBerubah={async () => { await muat(); onBerubah(); }}
        namaBarang={Object.fromEntries((m.barang || []).map((b) => [b.product_id || b.line_id, b.product_name]))} testId="pilih-roll-isi" />}
    </DetailPopup>
  );
}

function KirimanBaris({ m, p, currentUser, canManage, bolehPilih, onPilih, onBatal, onKeluarkan, onUlang, sibuk }) {
  const disusun = p.status === "disusun";
  const keterangan = (s) => (s.pindah ? "Surat jalan ini sekarang dibawa truk lain." : s.dikirim_ulang ? "Gagal kirim sebelumnya, dibawa lagi dengan surat jalan yang sama." : "");
  return (
    <li className="grid gap-1.5 border-t border-kn-divider py-3 first:border-t-0 first:pt-0" data-testid={`rinci-muatan-${m.urut}`}>
      <div className="flex flex-wrap items-center gap-2">
        <span className="text-fs-14 font-medium text-kn-text">{m.urut}. {m.customer_name}</span>
        <StatusBadge domain="kiriman" status={m.keadaan || "batal"} />
        {canManage && disusun && !m.surat_jalan.length && p.muatan.length + (p.jemput || []).length > 1 && (
          <Button kecil jenis="teks" className="ml-auto" disabled={sibuk} testId={`rinci-keluarkan-${m.urut}`} onClick={() => onKeluarkan(m)}>Keluarkan</Button>)}
      </div>
      <p className="text-fs-12 text-kn-text-2">{[m.order_number, m.dari > 1 ? `kiriman ${m.ke} dari ${m.dari}` : "", m.alamat_ringkas || m.tujuan].filter(Boolean).join(" · ")}</p>
      {!m.ada && <p className="text-fs-13 text-kn-warning-text">Kiriman ini sudah diubah sales. Keluarkan dari perjalanan ini.</p>}
      {m.hasil?.keadaan === "gagal" && <p className="text-fs-13 text-kn-danger-text" data-testid={`rinci-gagal-${m.urut}`}>{[`Gagal kirim: ${m.hasil.alasan || "tanpa alasan"}`, m.hasil.lanjutan].filter(Boolean).join(". ").replace(/\.\.$/, ".")}</p>}
      {(m.surat_jalan || []).length === 0 ? <p className="text-fs-13 text-kn-text">{barangTeks(m.barang)}</p> : m.surat_jalan.map((s) => (
        <div key={s.id} className="grid gap-1.5 rounded-lg bg-kn-neutral-soft p-2.5" data-testid={`rinci-sj-${s.id}`}>
          <p className="text-fs-13 text-kn-text"><b>{s.shipment_no}</b> · {s.qty_text}{s.qty_rolls ? `, ${formatQty(s.qty_rolls)} roll` : ""}</p>
          {(s.barang || []).length > 1 && <p className="text-fs-12 text-kn-text-2">{barangTeks(s.barang)}</p>}
          {keterangan(s) && <p className="text-fs-12 text-kn-text-2">{keterangan(s)}</p>}
          <div className="flex flex-wrap items-center gap-2">
            <DocumentActionsBar docType="shipment" sourceId={s.id} entityId={m.entity_id} number={s.shipment_no} label="Surat Jalan" esignable compact currentUser={currentUser} />
            {canManage && s.bisa_dibatalkan && <Button kecil jenis="teks" disabled={sibuk} testId={`rinci-sj-batal-${s.id}`} onClick={() => onBatal(s)}>Batalkan surat jalan</Button>}
          </div>
        </div>))}
      {disusun && <RollMuatan m={m} bolehPilih={bolehPilih} onPilih={onPilih} />}
      {(m.kurang || []).length > 0 && (
        <div className="grid gap-1 text-fs-13" data-testid={`rinci-kurang-${m.urut}`}>
          <p className="font-medium text-kn-text">{disusun ? "Belum dimuat" : "Tidak ikut, kembali ke papan Rencana kirim"}</p><KurangMuat rows={m.kurang} testId={`rinci-kurang-isi-${m.urut}`} /></div>)}
      {canManage && menungguUlang(m) && (
        <div className="flex flex-wrap items-center gap-2" data-testid={`rinci-ulang-${m.urut}`}>
          <Button kecil jenis="utama" disabled={sibuk} testId={`rinci-ulang-tombol-${m.urut}`} onClick={() => onUlang(m)}>Kirim ulang dengan truk lain</Button>
          <span className="text-fs-12 text-kn-text-2">Barangnya kembali ke gudang? Batalkan surat jalannya.</span></div>)}
    </li>
  );
}

export default function PerjalananRinci({ id, currentUser, canManage = false, canUpdate = false, onClose, onChanged }) {
  const [p, setP] = useState(null);
  const [galat, setGalat] = useState("");
  const [belum, setBelum] = useState([]);
  const [sibuk, setSibuk] = useState("");
  const [ubah, setUbah] = useState(false);
  const [ongkir, setOngkir] = useState(false);
  const [ulang, setUlang] = useState(null);
  const [ambil, setAmbil] = useState(null);
  const [pilih, setPilih] = useState(null);       // { m, g } — roll satu kiriman yang sedang dipilih
  const [cek, setCek] = useState(null);           // kesiapan kiriman yang belum bersurat jalan; null = tidak diperiksa
  const foto = useRef(null);
  const muat = useCallback(async () => {
    try { setP(await satuPerjalanan(id)); setGalat(""); } catch (e) { setGalat(apiErrorText(e, "Perjalanan belum bisa dimuat.")); }
  }, [id]);
  useEffect(() => { muat(); }, [muat]);
  // Sebelum menekan Terbitkan: siap tidaknya tiap kiriman beserta sebabnya. Gudang lain diperiksa petugas gudang itu.
  useEffect(() => {
    const belumSJ = canManage && p?.status === "disusun" ? p.muatan.filter((m) => m.ada && !m.surat_jalan.length) : [];
    let hidup = true;
    if (!belumSJ.length) { setCek(null); return undefined; }
    cekSiap(belumSJ, p.id).then((r) => { if (hidup) setCek(Array.isArray(r?.rows) ? r.rows : null); }).catch(() => { if (hidup) setCek(null); });
    return () => { hidup = false; };
  }, [p, canManage]);
  const jalankan = async (nama, kerja, kabar) => {
    setSibuk(nama); setGalat("");
    try {
      const r = await kerja();
      if (kabar && r !== null) notifySuccess(typeof kabar === "function" ? kabar(r) : kabar);
      await muat(); onChanged?.();
    } catch (e) { setGalat(apiErrorText(e, "Belum berhasil. Coba lagi.")); }
    setSibuk("");
  };
  const terbit = () => jalankan("terbit", async () => { const r = await terbitkanSJ(p); setBelum(r.belum || []); return r; },
    (r) => (r.terbit.length ? `${r.terbit.length} surat jalan terbit.` : ""));
  const batalSJ = async (s) => {
    const alasan = await askReason({ title: `Batalkan surat jalan ${s.shipment_no}?`, description: "Barangnya kembali ke gudang untuk pesanan yang sama. Surat jalan pengganti memakai nomor baru.",
      confirmLabel: "Batalkan surat jalan", danger: true });
    if (alasan) await jalankan("sj", () => batalkanSJ(s.id, alasan), `Surat jalan ${s.shipment_no} dibatalkan.`);
  };
  const keluarkan = async (m) => {
    if (!(await askConfirm({ title: `Keluarkan ${m.order_number} dari perjalanan ini?`, message: "Kirimannya kembali ke papan Rencana kirim dan bisa dimuat truk lain.", confirmLabel: "Keluarkan" }))) return;
    await jalankan("keluar", () => simpanPerjalanan(id, isiPerjalanan(p, p.muatan.filter((x) => x.id !== m.id))), `${m.order_number} dikeluarkan.`);
  };
  const batal = async () => {
    const alasan = await askReason({ title: `Batalkan perjalanan ${p.number}?`, description: "Kirimannya kembali ke papan Rencana kirim.", confirmLabel: "Batalkan perjalanan", danger: true });
    if (alasan) await jalankan("batal", () => batalkanPerjalanan(id, alasan), `Perjalanan ${p.number} dibatalkan.`);
  };
  const disusun = p?.status === "disusun";
  const adaSJ = (p?.muatan || []).some((m) => m.surat_jalan.length > 0);
  const bolehTerbit = canManage && can(currentUser?.permissions || {}, "wms", "update");
  const petugas = canManage || (canUpdate && p?.driver_user_id === currentUser?.id);
  const siapMuat = new Set(siapTerbit(p).map((x) => `${x.order_id}:${x.rencana_id}`)).size;      // kiriman yang rollnya sudah jelas (PP-03)
  const tertahan = Boolean(cek?.length && !cek.some((r) => r.ready));
  const perluPilih = (p?.muatan || []).filter((m) => (m.isi_truk || []).some((g) => !g.rolls.length)).length;
  const kurangArmada = p && (p.mode === "own_fleet" ? !(p.vehicle_plate && p.driver_name) : !p.tracking_no);
  const tuntaskan = Boolean(p?.belum_tuntas);      // keberangkatannya terhenti di tengah: diteruskan, bukan diulang
  const langkah = tuntaskan ? "lanjut" : !p || !disusun ? "" : !p.siap_berangkat ? "terbit" : p.muatan.length && !p.photos.length ? "foto" : "berangkat";
  const petunjuk = langkah === "lanjut" ? "Keberangkatannya terhenti sebelum semua kiriman tercatat. Tekan Lanjutkan keberangkatan." : langkah === "terbit" ? (siapMuat && tertahan ? "Rollnya sudah ada, tetapi belum boleh berangkat. Sebabnya tertulis di Kesiapan barang." : siapMuat ? `${siapMuat} kiriman siap dibuatkan surat jalan, isinya roll yang tertulis di bawah.` : perluPilih ? "Pilih dulu roll yang naik truk ini. Pesanannya dibagi ke beberapa truk, jadi gudang yang menentukan rollnya." : "Menunggu gudang selesai mengambil barangnya. Kiriman yang tidak jadi ikut bisa dikeluarkan.")
    : langkah && kurangArmada ? (p.mode === "own_fleet" ? "Isi kendaraan dan sopirnya lewat Ubah." : "Isi nomor resinya lewat Ubah.")
      : langkah === "foto" ? "Ambil foto muat sebelum berangkat." : langkah === "berangkat" ? (p.muatan.length ? "Semua surat jalan sudah terbit. Truk siap berangkat." : "Tinggal menjemput barang retur. Truk siap berangkat.") : "";
  const menu = [
    disusun && canManage && { key: "ubah", label: "Ubah perjalanan", onClick: () => setUbah(true), testId: "perjalanan-ubah" },
    disusun && canManage && p.muatan.length > 0 && { key: "ambil", label: "Daftar ambil barang", onClick: () => setAmbil(p.muatan), testId: "perjalanan-daftar-ambil" },
    p?.bisa_catat_ongkir && canManage && { key: "ongkir", label: "Catat ongkir", onClick: () => setOngkir(true), testId: "perjalanan-ongkir" },
    disusun && canManage && { key: "batal", label: "Batalkan perjalanan", bahaya: true, disabled: adaSJ, title: adaSJ ? "Batalkan dulu surat jalannya." : "", onClick: batal, testId: "perjalanan-batal" },
  ].filter(Boolean);
  return (
    <DetailPopup open onClose={onClose} title={p?.number || "Perjalanan"} testId="perjalanan-rinci" subtitle={p ? [tanggal(p.tanggal), p.armada].join(" · ") : ""}
      badges={p && <StatusBadge domain="perjalanan" status={p.status} testId="perjalanan-rinci-status" />}
      actions={menu.length ? <RowMenu label="Aksi lain perjalanan" testId="perjalanan-menu" items={menu} /> : null}
      footer={langkah ? (<>
        {langkah === "terbit" && bolehTerbit && <Button jenis="utama" sibuk={sibuk === "terbit"} disabled={!siapMuat || tertahan} onClick={terbit} testId="perjalanan-terbit">Terbitkan surat jalan</Button>}
        {langkah === "foto" && petugas && <Button jenis="utama" icon={Camera} sibuk={sibuk === "foto"} onClick={() => foto.current?.click()} testId="perjalanan-foto">Foto muat</Button>}
        {["berangkat", "lanjut"].includes(langkah) && petugas && <Button jenis="utama" sibuk={sibuk === "berangkat"} disabled={Boolean(kurangArmada)} testId="perjalanan-berangkat"
          onClick={() => jalankan("berangkat", () => berangkatDenganTanya(id), `Perjalanan ${p.number} berangkat.`)}>{tuntaskan ? "Lanjutkan keberangkatan" : "Berangkat"}</Button>}
      </>) : null}>
      {galat && <ErrorNotice message={galat} onRetry={p ? undefined : muat} testId="perjalanan-rinci-galat" />}
      {p && (
        <div className="grid grid-cols-1 gap-4">
          {petunjuk && <p className="text-fs-13 text-kn-text" data-testid="perjalanan-petunjuk">{petunjuk}</p>}
          {belum.length > 0 && (
            <ul className="grid gap-1" data-testid="perjalanan-belum" role="alert">
              {belum.map((b) => <li key={b.order_id} className="text-fs-13 text-kn-warning-text">{b.customer_name} ({b.order_number}): {b.sebab}</li>)}
            </ul>)}
          {cek?.length > 0 && belum.length === 0 && <section aria-label="Kesiapan barang"><h4 className="mb-2 text-fs-13 font-semibold text-kn-text">Kesiapan barang</h4><KesiapanKiriman rows={cek} testId="perjalanan-siap" /></section>}
          {p.gudang_asal && <p className="text-fs-13 text-kn-text" data-testid="perjalanan-gudang">Berangkat dari {p.gudang_asal}</p>}
          {p.catatan && <p className="text-fs-13 text-kn-text">Catatan: {p.catatan}</p>}
          <ol className="grid grid-cols-1">
            {p.muatan.map((m) => <KirimanBaris key={m.id} m={m} p={p} currentUser={currentUser} canManage={canManage} bolehPilih={can(currentUser?.permissions || {}, "wms", "update")} onPilih={(x, g) => setPilih({ m: x, g })} onBatal={batalSJ} onKeluarkan={keluarkan} onUlang={setUlang} sibuk={Boolean(sibuk)} />)}
          </ol>
          {p.jumlah_lain > 0 && <p className="text-fs-13 text-kn-text-2" data-testid="rinci-lain">{p.jumlah_lain} tujuan lain di kendaraan ini milik PT atau sales lain.</p>}
          {(p.jemput || []).length > 0 && (
            <section className="grid gap-2 border-t border-kn-divider pt-3" aria-label="Jemput barang retur" data-testid="rinci-jemput">
              <h4 className="text-fs-13 font-semibold text-kn-text">Jemput barang retur</h4>
              {p.jemput.map((j) => (
                <div key={j.return_id} className="flex flex-wrap items-start justify-between gap-2 text-fs-13" data-testid={`rinci-jemput-${j.return_id}`}>
                  <span className="min-w-0"><span className="block font-medium text-kn-text">{j.customer_name}</span>
                    <span className="block text-fs-12 text-kn-text-2">{[j.return_number, j.alamat, barangTeks(j.barang), j.catatan].filter(Boolean).join(" · ")}</span>
                    {j.posisi && <span className="block text-fs-13"><PosisiSel posisi={j.posisi} testId={`rinci-jemput-posisi-${j.return_id}`} /></span>}</span>
                  <StatusBadge domain="jemput_retur" status={j.status} /></div>))}
            </section>)}
          {adaSJ && (
            <section className="grid gap-2 border-t border-kn-divider pt-3" aria-label="Surat rekap">
              <h4 className="text-fs-13 font-semibold text-kn-text">Surat rekap semua surat jalan</h4>
              <DocumentActionsBar docType="trip_recap" sourceId={p.id} number={p.number} entityId={p.entity_ids?.length === 1 ? p.entity_ids[0] : undefined} label="Surat Rekap Perjalanan" esignable
                currentUser={currentUser} />
            </section>)}
          {(p.photos.length > 0 || (disusun && petugas && langkah !== "foto")) && (
            <section className="grid gap-2 border-t border-kn-divider pt-3" aria-label="Foto muat">
              <h4 className="text-fs-13 font-semibold text-kn-text">Foto perjalanan</h4>
              <div className="flex flex-wrap items-center gap-2">
                {p.photos.map((f) => <div key={f.id} className="h-20 w-20 overflow-hidden rounded-lg"><DeliveryPhoto url={`${API}/logistics/perjalanan/${p.id}/foto/${f.id}`} alt={`Foto ${f.kind === "jemput" ? "jemput retur" : "muat"} ${p.number}`} /></div>)}
                {disusun && petugas && langkah !== "foto" && <Button kecil icon={Camera} sibuk={sibuk === "foto"} onClick={() => foto.current?.click()}>Tambah foto</Button>}
              </div>
            </section>)}
          <Obrolan tipe="perjalanan_kirim" id={p.id} judul="Obrolan perjalanan ini" />
          <input ref={foto} type="file" accept="image/*" capture="environment" className="hidden" data-testid="perjalanan-foto-berkas"
            onChange={(e) => { const f = e.target.files?.[0]; e.target.value = ""; if (f) jalankan("foto", () => unggahFoto(id, f), "Foto muat tersimpan."); }} />
        </div>)}
      {ongkir && <OngkirForm sumber={{ jenis: "perjalanan", id: p.id, number: p.number }} onClose={() => setOngkir(false)} onSaved={() => setOngkir(false)} />}
      {pilih && <PilihRoll m={pilih.m} g={pilih.g} p={p} user={currentUser} onClose={() => setPilih(null)} onBerubah={() => { muat(); onChanged?.(); }} />}
      {ambil && <DaftarAmbil kiriman={ambil} judul={`Daftar ambil ${p.number}`} onClose={() => setAmbil(null)} />}
      {ulang && <PerjalananForm kiriman={[{ ...ulang, keadaan: "gagal", baris: ulang.semua_barang || ulang.barang }]} alasanAwal={`Kirim ulang: ${ulang.hasil.alasan || "gagal kirim"}`}
        onClose={() => setUlang(null)} onSaved={() => { setUlang(null); muat(); onChanged?.(); }} />}
      {ubah && <PerjalananForm perjalanan={p} onClose={() => setUbah(false)} onSaved={() => { setUbah(false); muat(); onChanged?.(); }} />}
    </DetailPopup>
  );
}
