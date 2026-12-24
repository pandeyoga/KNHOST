/**
 * SuratJalan — kedatangan barang di HP: foto surat jalan, cek hasil bacaan, hitung roll. Tombol utamanya langsung membuka
 * kamera; pengirim dan PO dipilih sesudah fotonya ada. Satu surat jalan untuk beberapa PT dipecah sendiri per PT.
 */
import { useEffect, useRef, useState } from "react";
import { Check, Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import Button, { IconButton } from "../../../components/Button";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import SearchInput from "../../../components/SearchInput";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import { formatDate } from "../../../utils/formatters";
import { errText, grnApi, sha256Hex, shrinkImage } from "../../wms/grn/grnApi";
import { ChipSaring, Judul, KartuKerja, Keadaan, Subhalaman, TombolBawah, cocokCari, useMuat } from "./bagian";
import SuratJalanRinci from "./SuratJalanRinci";
import TombolFoto from "./TombolFoto";

const SELESAI = ["closed", "rejected", "cancelled"];

/** Foto sudah diambil: pilih pengirim dan PO, simpan, baca. */
function Baru({ awal, onTutup, onJadi }) {
  const [foto, setFoto] = useState([]);
  const [mitra, setMitra] = useState([]);
  const [siapa, setSiapa] = useState("");
  const [po, setPo] = useState([]);          // PO terbuka pengirim itu di semua PT
  const [pilih, setPilih] = useState([]);
  const [tahap, setTahap] = useState("");
  const [galat, setGalat] = useState("");
  const tambah = async (berkas) => {
    for (const f of berkas) {
      const kecil = await shrinkImage(f);
      const originalSha = await sha256Hex(f);
      setFoto((x) => [...x, { ...kecil, originalSha, gambar: URL.createObjectURL(kecil.file), kunci: `${f.name}-${x.length}` }]);
    }
  };
  const mulai = useRef(false);
  useEffect(() => {
    if (mulai.current) return;
    mulai.current = true; tambah(awal || []);
    Promise.all(["supplier", "makloon"].map((j) => grnApi.partners(j).then((r) => r.map((p) => ({ ...p, jenis: j }))).catch(() => [])))
      .then((r) => setMitra(r.flat()));
  }, []);   // eslint-disable-line react-hooks/exhaustive-deps
  const m = mitra.find((x) => `${x.jenis}:${x.partner_id}` === siapa);
  useEffect(() => {
    setPo([]); setPilih([]);
    if (!m) return;
    if (m.jenis === "makloon") { setPo(m.open_docs); setPilih(m.open_docs.length === 1 ? [m.open_docs[0].id] : []); return; }
    grnApi.arrivalCandidates(m.partner_id).then((d) => {
      const semua = (d.sites || []).flatMap((s) => s.pos);
      setPo(semua); setPilih(semua.length === 1 ? [semua[0].id] : []);
    }).catch((e) => setGalat(errText(e, "Daftar PO gagal dimuat.")));
  }, [m]);
  const simpan = async () => {
    setGalat(""); setTahap("Menyimpan foto");
    try {
      const terpilih = po.filter((d) => pilih.includes(d.id));
      let daftar;
      if (m.jenis === "makloon") daftar = [await grnApi.create({ partner_type: "makloon", partner_id: m.partner_id, warehouse_id: terpilih[0].warehouse_id, po_ids: [], mko_ids: pilih })];
      else if (new Set(terpilih.map((d) => d.entity_id)).size > 1) daftar = (await grnApi.createArrival({ partner_id: m.partner_id, po_ids: pilih })).grns || [];
      else daftar = [await axios.post(`${API}/goods-receipts`, { partner_type: "supplier", partner_id: m.partner_id, warehouse_id: terpilih[0].warehouse_id, po_ids: pilih, mko_ids: [] },
        { headers: { "X-Entity-Id": terpilih[0].entity_id } }).then((r) => r.data)];
      rememberDocEntities(daftar);
      let pertama = null;
      for (const awalnya of daftar) {
        let g = awalnya;
        for (const f of foto) g = (await grnApi.upload(g.id, f.file, g.version, f.originalSha)).grn;
        if (foto.length && g.ocr_enabled && g.status === "draft") {
          setTahap("Membaca surat jalan");
          g = await grnApi.post(g.id, "read", { expected_version: g.version }).catch(() => g);   // bisa dibaca ulang dari rinciannya
        }
        pertama = pertama || g;
      }
      onJadi(pertama);
    } catch (e) { setGalat(errText(e, "Kedatangan belum tersimpan.")); } finally { setTahap(""); }
  };
  return (
    <Subhalaman judul="Kedatangan baru" onTutup={onTutup} testId="hp-sj-baru">
      <div className="grid grid-cols-3 gap-2" data-testid="hp-sj-foto">
        {foto.map((f, i) => (
          <div key={f.kunci} className="relative overflow-hidden rounded-xl border border-kn-border">
            <img src={f.gambar} alt={`Foto surat jalan ${i + 1}`} className="h-28 w-full object-cover" />
            <span className="absolute right-0 top-0 bg-kn-surface/90"><IconButton icon={Trash2} label={`Buang foto ${i + 1}`} onClick={() => setFoto((x) => x.filter((y) => y !== f))} /></span>
          </div>))}
      </div>
      <TombolFoto jenis="biasa" onFoto={tambah} testId="hp-sj-foto-lagi">{foto.length ? "Tambah halaman" : "Foto surat jalan"}</TombolFoto>
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-sj-galat" />
      <label className="block"><span className="field-label">Barang dari siapa?</span>
        <KNSelect className="kn-input-touch text-left" searchable value={siapa} onValueChange={setSiapa} placeholder="Pilih pengirim" data-testid="hp-sj-pengirim"
          options={mitra.map((x) => ({ value: `${x.jenis}:${x.partner_id}`, label: x.partner_name }))} /></label>
      {m && po.length > 0 && (
        <div className="m-card px-3" data-testid="hp-sj-po"><Judul><span className="block pt-3">{m.jenis === "makloon" ? "Untuk pekerjaan mana?" : "Untuk PO mana?"}</span></Judul>
          {po.map((d) => (
            <button key={d.id} type="button" className="m-list-row m-press min-h-touch w-full text-left" aria-pressed={pilih.includes(d.id)} data-testid={`hp-sj-po-${d.id}`}
              onClick={() => setPilih((x) => (x.includes(d.id) ? x.filter((y) => y !== d.id) : [...x, d.id]))}>
              <span className={`grid h-6 w-6 shrink-0 place-items-center rounded border ${pilih.includes(d.id) ? "border-kn-action bg-kn-action text-white" : "border-kn-border-strong"}`}>
                {pilih.includes(d.id) && <Check size={16} aria-hidden="true" />}</span>
              <span className="min-w-0 flex-1 kn-hp-info">{d.number}</span>{d.entity_id && <EntityBadge entityId={d.entity_id} />}
            </button>))}
        </div>
      )}
      {m && po.length === 0 && <p className="kn-hp-support">Memuat PO yang menunggu barang.</p>}
      <TombolBawah testId="hp-sj-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" disabled={!m || !pilih.length} sibuk={Boolean(tahap)} onClick={simpan} testId="hp-sj-simpan">
        {tahap || (foto.length ? "Simpan dan baca" : "Simpan tanpa foto")}</Button></TombolBawah>
    </Subhalaman>
  );
}

export default function SuratJalan({ user, buka, muatan, selesaiMuatan }) {
  const daftar = useMuat("/goods-receipts", { topik: ["inbound", "goods-receipts"] });
  const [q, setQ] = useState("");
  const [bagian, setBagian] = useState("jalan");
  const [baru, setBaru] = useState(null);
  const [pilih, setPilih] = useState("");
  useEffect(() => {
    if (!muatan) return;
    if (muatan.foto) setBaru(muatan.foto);
    if (muatan.ref?.id) setPilih(muatan.ref.id);
    selesaiMuatan?.();
  }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  if (baru) return <Baru awal={baru} onTutup={() => setBaru(null)} onJadi={(g) => { setBaru(null); setPilih(g?.id || ""); daftar.muat({ quiet: true }); }} />;
  if (pilih) return <SuratJalanRinci id={pilih} user={user} buka={buka} onTutup={() => { setPilih(""); daftar.muat({ quiet: true }); }} />;
  const jalan = daftar.baris.filter((g) => !SELESAI.includes(g.status));
  const tampil = (q.trim() ? daftar.baris : bagian === "jalan" ? jalan : daftar.baris.filter((g) => SELESAI.includes(g.status)))
    .filter((g) => cocokCari(q, g.number, g.partner_name, g.dn_number, g.warehouse_name));
  const boleh = can(user?.permissions, "goods_receipt", "create");
  return (
    <div className="space-y-3" data-testid="hp-surat-jalan">
      <SearchInput value={q} onChange={setQ} placeholder="Cari pengirim atau nomor surat jalan" ariaLabel="Cari kedatangan" testId="hp-sj-cari" className="kn-search-touch" />
      <ChipSaring testId="hp-sj-bagian" nilai={q.trim() ? "" : bagian} onPilih={(k) => { setQ(""); setBagian(k); }} pilihan={[
        { key: "jalan", label: "Belum selesai", n: jalan.length }, { key: "selesai", label: "Sudah selesai" }]} />
      <Keadaan muat={daftar} apa="kedatangan" jumlah={tampil.length} saring={Boolean(q.trim())} onReset={() => setQ("")}
        kosong="Tidak ada kedatangan yang belum selesai." testId="hp-sj">
        <div className="space-y-2" data-testid="hp-sj-daftar">
          {tampil.map((g) => (
            <KartuKerja key={g.id} testId={`hp-sj-${g.id}`} className={daftar.segar(g.id)} judul={g.partner_name} pt={g.work_entity_id || g.entity_id} onBuka={() => setPilih(g.id)}
              lencana={<StatusBadge status={g.status} domain="grn" />}
              keterangan={[g.dn_number ? `Surat jalan ${g.dn_number}` : "Nomor surat jalan belum diisi", `${g.warehouse_name} · ${formatDate(g.created_at)}`, g.number]} />))}
        </div>
      </Keadaan>
      {boleh && <TombolBawah testId="hp-sj-utama"><TombolFoto onFoto={setBaru} testId="hp-sj-kamera" /></TombolBawah>}
    </div>
  );
}
