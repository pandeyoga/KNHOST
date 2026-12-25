/**
 * Kedatangan — barang yang sudah diterima gudang dan menunggu pemeriksa mutu: satu kartu per kedatangan, dua tahapnya terlihat
 * (cacat 4 poin oleh QC, warna dan handfeel oleh MD Quality), tombol Periksa langsung membuka rollnya.
 */
import { useEffect, useState } from "react";
import { CheckCircle2, Circle } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { rememberDocEntities } from "../../../services/docEntityRegistry";
import { can } from "../../../config/roles";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import SearchInput from "../../../components/SearchInput";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { SPK_TERBUKA } from "../../inspections/aturanSpk";
import { ChipSaring, KartuKerja, Keadaan, cocokCari, useMuat } from "../bersama/bagian";
import SpkRinci from "./SpkRinci";

const selesai = (s) => Boolean(s) && !SPK_TERBUKA.includes(s.status);

function Tahap({ nama, spk }) {
  const beres = selesai(spk) || Boolean(spk?.total && spk.checked >= spk.total);
  const I = beres ? CheckCircle2 : Circle;
  const ket = !spk ? "belum mulai" : selesai(spk) ? spk.decision_label || "selesai" : `${spk.checked} dari ${spk.total} roll${spk.assigned_name ? `, ${spk.assigned_name}` : ""}`;
  return <span className="flex items-start gap-2 kn-hp-support"><I size={18} className={`mt-0.5 shrink-0 ${beres ? "text-kn-success-text" : "text-kn-text-2"}`} aria-hidden="true" /><span>{nama}: {ket}</span></span>;
}

export default function Kedatangan({ user, muatan, selesaiMuatan }) {
  const daftar = useMuat("/inbound/qc/queue", { topik: ["inbound", "inspections"] });
  const [q, setQ] = useState("");
  const [saring, setSaring] = useState("perlu");
  const [buka, setBuka] = useState(null);
  const [sibuk, setSibuk] = useState("");
  const [galat, setGalat] = useState("");
  const niat = useIntentKey("hp-qc4");
  const qc = can(user?.permissions, "qc", "inspect");
  const md = can(user?.permissions, "md_quality", "inspect");
  useEffect(() => { if (muatan?.cari) setQ(muatan.cari); if (muatan) selesaiMuatan?.(); }, [muatan]);   // eslint-disable-line react-hooks/exhaustive-deps
  const tutup = () => { setBuka(null); daftar.muat({ quiet: true }); };
  if (buka) return <SpkRinci {...buka} user={user} onTutup={tutup} />;

  const perlu = (t) => (qc && !selesai(t.qc_spk)) || (md && !selesai(t.inspection) && Boolean(t.inspection)) || (!qc && !md);
  const cocok = daftar.baris.filter((t) => cocokCari(q, t.po_number, t.product_name, t.supplier_name, t.grn_number, t.supplier_dn_number, t.lot, t.inspection?.number, t.qc_spk?.number));
  const baris = q.trim() ? cocok : cocok.filter((t) => perlu(t) === (saring === "perlu"));
  const n = daftar.baris.filter(perlu).length;
  const periksa = async (t) => {
    if (t.qc_spk) { setBuka({ id: t.qc_spk.id, langsung: true }); return; }
    setSibuk(t.id); setGalat("");
    try {
      const isi = { task_id: t.id, hanya_pertama: true };   // daftar yang belum dimuat ulang tidak membuat SPK kedua
      const d = await niat.send(isi, (k) => axios.post(`${API}/inspections/qc-4point`, isi, { headers: { "Idempotency-Key": k } }).then((r) => r.data));
      rememberDocEntities([d]); setBuka({ id: d.id, langsung: true });
    } catch (e) { setGalat(apiErrorText(e, "Pemeriksaan belum bisa dimulai. Coba lagi.")); } finally { setSibuk(""); }
  };
  return (
    <div className="space-y-3" data-testid="hp-kedatangan">
      <SearchInput value={q} onChange={setQ} placeholder="Cari PO, barang, atau pemasok" testId="hp-kedatangan-cari" className="kn-search-touch" />
      <ChipSaring testId="hp-kedatangan-saring" nilai={q.trim() ? "" : saring} onPilih={(k) => { setQ(""); setSaring(k); }}
        pilihan={[{ key: "perlu", label: "Perlu diperiksa", n: daftar.data ? n : undefined }, { key: "sudah", label: "Menunggu yang lain", n: daftar.data ? daftar.baris.length - n : undefined }]} />
      <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-kedatangan-galat" />
      <Keadaan muat={daftar} apa="kedatangan" jumlah={baris.length} saring={Boolean(q.trim())} onReset={() => setQ("")} testId="hp-kedatangan-daftar"
        kosong={saring === "perlu" ? "Tidak ada kedatangan yang menunggu Anda." : "Tidak ada kedatangan yang menunggu petugas lain."}>
        <div className="space-y-2">
          {baris.map((t) => (
            <KartuKerja key={t.id} testId={`hp-kedatangan-${t.id}`} className={daftar.segar(t.id)} judul={t.product_name || t.sku || "Barang tanpa nama"} pt={t.entity_id}
              keterangan={[[t.supplier_name, t.po_number].filter(Boolean).join(" · "), [`${formatQty(t.received_qty ?? t.expected_qty)} ${t.unit || ""}`.trim(), t.warehouse_name].filter(Boolean).join(" · ")]}
              aksi={<>
                {qc && !selesai(t.qc_spk) && <Button jenis="utama" className="btn-touch" sibuk={sibuk === t.id} disabled={Boolean(sibuk)} onClick={() => periksa(t)} testId={`hp-kedatangan-periksa-${t.id}`}>{t.qc_spk?.checked ? "Lanjut periksa" : "Periksa"}</Button>}
                {md && t.inspection && <Button jenis={qc ? "biasa" : "utama"} className="btn-touch" onClick={() => setBuka({ id: t.inspection.id, langsung: true })} testId={`hp-kedatangan-md-${t.id}`}>Warna dan handfeel</Button>}
                {!md && t.inspection && <Button className="btn-touch" onClick={() => setBuka({ id: t.inspection.id })} testId={`hp-kedatangan-spk-${t.id}`}>Lihat SPK</Button>}
              </>}>
              <span className="grid gap-1"><Tahap nama="Cacat 4 poin" spk={t.qc_spk} /><Tahap nama="Warna dan handfeel" spk={t.inspection} /></span>
            </KartuKerja>))}
        </div>
      </Keadaan>
    </div>
  );
}
