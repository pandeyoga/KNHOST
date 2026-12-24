/**
 * SuratJalanRinci — satu kedatangan: cek hasil bacaan surat jalan (yang berhak), hitung roll dengan memindai label atau mengetik
 * ukurannya, lalu cek selisih. Yang bukan bagian orang ini cukup satu kalimat: siapa yang ditunggu.
 */
import { useCallback, useEffect, useState } from "react";
import { MapPin, Plus, Undo2 } from "lucide-react";
import { askConfirm } from "../../../services/confirmService";
import Button, { IconButton } from "../../../components/Button";
import DecimalInput from "../../../components/DecimalInput";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import StatusBadge from "../../../components/StatusBadge";
import { can } from "../../../config/roles";
import useDomainEnums from "../../../hooks/useDomainEnums";
import useIntentKey from "../../../hooks/useIntentKey";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatQty } from "../../../utils/formatters";
import GrnOcrDraft from "../../wms/grn/GrnOcrDraft";
import GrnPackingChecklist from "../../wms/grn/GrnPackingChecklist";
import GrnReconPanel from "../../wms/grn/GrnReconPanel";
import GrnReviewPanel from "../../wms/grn/GrnReviewPanel";
import { errText, grnApi } from "../../wms/grn/grnApi";
import KotakPindai from "../pindai/KotakPindai";
import { ChipSaring, Judul, KartuKerja, Keadaan, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

const KOSONG = { panjang: "", kg: "", lot: "", grade: "A" };

function Hitung({ grn, onUbah }) {
  const baris = (grn.lines || []).filter((l) => !l.is_non_stock && l.decision === "accept" && l.target);
  const [no, setNo] = useState(baris[0]?.line_no);
  const [f, setF] = useState(KOSONG);
  const [urut, setUrut] = useState(null);
  const [hasil, setHasil] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const [rolls, setRolls] = useState([]);
  const { options } = useDomainEnums();
  const l = baris.find((x) => x.line_no === no) || baris[0];
  const niat = useIntentKey(`grn-${grn.id}-${l?.line_no}`);
  const muatRoll = useCallback(() => grnApi.rolls(grn.id).then(setRolls).catch(() => {}), [grn.id]);
  useEffect(() => { muatRoll(); }, [muatRoll, grn.version]);
  if (!l) return <p className="notice-bar" data-testid="hp-sj-tanpa-baris">Belum ada barang yang ditetapkan untuk dihitung.</p>;
  const t = l.target;
  const sisa = l.role === "byproduct";
  const satuan = [t.unit, t.base_unit].find((u) => u && u.toLowerCase() !== "kg") || "";
  const jalan = async (fn, kalimat) => {
    setSibuk(true);
    try { const r = await fn(); onUbah(r?.grn || r); setHasil(kalimat ? { jenis: "cocok", ...kalimat(r) } : null); return true; }
    catch (e) { const ganda = e.response?.data?.detail?.code === "DUPLICATE"; setHasil({ jenis: ganda ? "ganda" : "gagal", teks: ganda ? "Roll ini sudah dihitung" : errText(e, "Belum tercatat. Coba lagi.") }); return false; }
    finally { setSibuk(false); }
  };
  const tercatat = (r) => ({ teks: `${r?.roll?.roll_no || "Roll"} tercatat`, rinci: `${formatQty(r?.roll?.length_initial)} ${r?.roll?.unit || ""}`.trim() });
  const pindai = (kode) => { const isi = { raw: kode }; return jalan(() => niat.send({ scan: isi }, (k) => grnApi.post(grn.id, `lines/${l.line_no}/scan-label`, isi, k)), tercatat); };
  const tambah = async () => {
    const isi = { length: parseDecimal(f.panjang) || 0, length_unit: sisa ? "" : satuan, weight_kg: parseDecimal(f.kg) || 0, lot: f.lot, grade: f.grade, expected_seq: urut };
    if (await jalan(() => niat.send({ roll: isi }, (k) => grnApi.post(grn.id, `lines/${l.line_no}/rolls`, isi, k)), tercatat)) { setF((x) => ({ ...x, panjang: "", kg: "" })); setUrut(null); }
  };
  const milik = rolls.filter((r) => r.grn_line_no === l.line_no);
  const total = baris.reduce((s, x) => s + (x.counted?.rolls || 0), 0);
  const selesai = async () => {
    if (await askConfirm({ title: "Selesai menghitung?", message: `${total} roll dihitung. Sesudah ini jumlahnya dicocokkan dengan surat jalan.`, confirmLabel: "Selesai hitung" })) {
      jalan(() => grnApi.post(grn.id, "finish-count", { expected_version: grn.version }));
    }
  };
  return (
    <>
      {t.type === "po_task" && <KotakPindai testId="hp-sj-pindai" label="Pindai label pemasok" placeholder="Pindai label pemasok" terus onKode={pindai} sibuk={sibuk} hasil={hasil} />}
      {baris.length > 1 && <ChipSaring testId="hp-sj-baris" nilai={l.line_no} onPilih={(k) => { setNo(k); setHasil(null); setUrut(null); }}
        pilihan={baris.map((x) => ({ key: x.line_no, label: x.target.product_name, n: x.counted?.rolls || 0 }))} />}
      <div className="m-card space-y-2 p-3" data-testid={`hp-sj-hitung-${l.line_no}`}>
        <p className="kn-hp-title">{t.product_name}</p>
        <Rinci isi={[["PO", t.po_number || t.mko_number], ["Barang pemasok", [t.supplier_item_name, t.supplier_color].filter(Boolean).join(", ")],
          ["Sudah dihitung", `${l.counted?.rolls || 0} roll, ${formatQty(l.counted?.qty || 0)} ${t.unit || ""}`]]} />
      </div>
      {(l.expected_rolls || []).length > 0 && <GrnPackingChecklist ln={l} unit={t.unit} picked={urut} editable
        onPick={(r) => { setUrut(r ? r.seq : null); if (r) setF((x) => ({ ...x, lot: r.lot || x.lot, grade: r.grade || x.grade })); }} />}
      <form className="m-card grid grid-cols-2 gap-2 p-3" onSubmit={(e) => { e.preventDefault(); tambah(); }} data-testid="hp-sj-ketik">
        <div className="col-span-2"><Judul>{urut ? `Ukur roll nomor ${urut}` : "Tanpa label pemasok"}</Judul></div>
        {(sisa || satuan) && <label><span className="field-label">{sisa ? "Jumlah sisa" : `Panjang (${satuan})`}</span>
          <DecimalInput className="kn-input-touch" value={f.panjang} onChange={(v) => setF((x) => ({ ...x, panjang: v }))} data-testid="hp-sj-panjang" /></label>}
        <label><span className="field-label">Berat (kg)</span><DecimalInput className="kn-input-touch" value={f.kg} onChange={(v) => setF((x) => ({ ...x, kg: v }))} data-testid="hp-sj-kg" /></label>
        <label><span className="field-label">Lot</span><input className="kn-input-touch" value={f.lot} onChange={(e) => setF((x) => ({ ...x, lot: e.target.value }))} data-testid="hp-sj-lot" /></label>
        <label><span className="field-label">Grade</span><KNSelect className="kn-input-touch text-left" value={f.grade} onValueChange={(v) => setF((x) => ({ ...x, grade: v }))} options={options("grade")} data-testid="hp-sj-grade" /></label>
        <Button type="submit" className="btn-touch col-span-2 justify-center" icon={Plus} sibuk={sibuk} disabled={!(parseDecimal(f.panjang) > 0 || parseDecimal(f.kg) > 0)} testId="hp-sj-tambah">Tambah roll</Button>
      </form>
      {milik.length > 0 && (
        <div className="m-card px-3" data-testid="hp-sj-rolls">
          {[...milik].reverse().map((r) => (
            <div key={r.id} className="m-list-row min-h-touch" data-testid={`hp-sj-roll-${r.id}`}>
              <span className="min-w-0 flex-1"><span className="block kn-hp-info">{r.roll_no || "Roll makloon"}</span><span className="block kn-hp-support">{[r.lot && `lot ${r.lot}`, r.grade && `grade ${r.grade}`].filter(Boolean).join(" · ")}</span></span>
              <b className="shrink-0 tabular-nums kn-hp-info">{formatQty(r.length_initial)} {r.unit}</b>
              {["receiving", "makloon"].includes(r.status) && <IconButton icon={Undo2} label={`Batalkan ${r.roll_no || "roll"}`} onClick={() => jalan(() => grnApi.del(grn.id, `rolls/${r.id}`))} testId={`hp-sj-batal-${r.id}`} />}
            </div>))}
        </div>
      )}
      <TombolBawah testId="hp-sj-hitung-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" disabled={!total} sibuk={sibuk} onClick={selesai} testId="hp-sj-selesai-hitung">Selesai hitung {total} roll</Button></TombolBawah>
    </>
  );
}

function Selesai({ grn, buka }) {
  const [rolls, setRolls] = useState([]);
  useEffect(() => { grnApi.rolls(grn.id).then((r) => setRolls(r.filter((x) => x.roll_no))).catch(() => {}); }, [grn.id]);
  if (!rolls.length) return null;
  return <TombolBawah testId="hp-sj-tutup-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" icon={MapPin} testId="hp-sj-ke-rak"
    onClick={() => buka("rak", { rolls: rolls.map((r) => ({ warehouse_id: grn.warehouse_id, ...r })), dari: grn.dn?.number || grn.number })}>Taruh {rolls.length} roll di rak</Button></TombolBawah>;
}

export default function SuratJalanRinci({ id, user, buka, onTutup }) {
  const m = useMuat(`/goods-receipts/${id}`, { topik: ["inbound", "goods-receipts"] });
  const [baru, setBaru] = useState(null);
  const [galat, setGalat] = useState("");
  const izin = (a) => can(user?.permissions, "goods_receipt", a);
  const g = baru && (!m.data || baru.version >= m.data.version) ? baru : m.data;
  const sedangDibaca = g?.status === "reading";
  const muatUlang = m.muat;
  useEffect(() => {
    if (!sedangDibaca) return undefined;
    const t = setInterval(() => { setBaru(null); muatUlang({ quiet: true }); }, 5000);
    return () => clearInterval(t);
  }, [sedangDibaca, muatUlang]);
  const cek = g && ["draft", "reading", "review"].includes(g.status);
  return (
    <Subhalaman judul={g?.partner_name || "Kedatangan"} onTutup={onTutup} testId="hp-sj-rinci">
      <Keadaan muat={m} apa="kedatangan" testId="hp-sj-rinci">
        {g && (
          <>
            <KartuKerja judul={g.dn?.number ? `Surat jalan ${g.dn.number}` : "Nomor surat jalan belum diisi"} pt={g.entity_id} lencana={<StatusBadge status={g.status} domain="grn" testId="hp-sj-status" />}
              keterangan={[g.number, (g.reject_reason || g.cancel_reason) && `Alasan: ${g.reject_reason || g.cancel_reason}`,
                (g.arrival?.siblings || []).length > 1 && `Satu surat jalan dengan ${g.arrival.siblings.filter((s) => s.id !== g.id).map((s) => s.number).join(", ")}`]} />
            <ErrorNotice message={galat} onDismiss={() => setGalat("")} testId="hp-sj-rinci-galat" />
            {cek && izin("review") && <div className="m-card p-3 hp-layar-bersama"><GrnReviewPanel grn={g} onChange={setBaru} canReview /></div>}
            {cek && !izin("review") && (<>
              <p className="notice-bar" data-testid="hp-sj-menunggu">{sedangDibaca ? "Surat jalan sedang dibaca." : "Foto sudah masuk. Admin Gudang mengecek bacaannya dulu, lalu rollnya bisa dihitung di sini."}</p>
              <GrnOcrDraft grn={g} /></>)}
            {g.status === "counting" && (izin("count") ? <Hitung grn={g} onUbah={(x) => { if (x?.id) setBaru(x); }} /> : <p className="notice-bar">Sedang dihitung petugas gudang.</p>)}
            {["reconcile", "closing"].includes(g.status) && (izin("review") || izin("close")
              ? <div className="m-card p-3 hp-layar-bersama"><GrnReconPanel grn={g} onChange={setBaru} canReview={izin("review")} canClose={izin("close")} /></div>
              : <p className="notice-bar" data-testid="hp-sj-menunggu-selisih">Hitungan selesai. Admin Gudang mencocokkan dengan surat jalan.</p>)}
            {g.status === "closed" && <Selesai grn={g} buka={buka} />}
          </>
        )}
      </Keadaan>
    </Subhalaman>
  );
}
