/**
 * SuratJalanRinci — satu kedatangan: cek hasil bacaan surat jalan (yang berhak), hitung roll dengan memindai label atau mengetik
 * ukurannya, lalu cek selisih. Yang bukan bagian orang ini cukup satu kalimat: siapa yang ditunggu.
 */
import { useCallback, useEffect, useRef, useState } from "react";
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
import { milikSaya } from "../../../utils/offlineQueue";
import { formatQty } from "../../../utils/formatters";
import GrnOcrDraft from "../../wms/grn/GrnOcrDraft";
import GrnPackingChecklist from "../../wms/grn/GrnPackingChecklist";
import GrnReconPanel from "../../wms/grn/GrnReconPanel";
import GrnReviewPanel from "../../wms/grn/GrnReviewPanel";
import { errText, GRN, grnApi } from "../../wms/grn/grnApi";
import { selesaiGrn } from "../../wms/grn/selesaiGrn";
import { KODE_ROLL_TADI, kirimSambilTanya, pilihRoll, tanyaRollTadi } from "../../wms/grn/rollTadi";
import { useAntrean } from "../antrean/DaftarAntrean";
import { jawabanLabel, jawabLabel } from "../antrean/isianAntrean";
import KotakPindai from "../pindai/KotakPindai";
import usePindai from "../pindai/usePindai";
import { ChipSaring, Judul, KartuKerja, Keadaan, Rinci, Subhalaman, TombolBawah, useMuat } from "./bagian";

const KOSONG = { panjang: "", kg: "", lot: "", grade: "A" };

function Hitung({ grn, onUbah, onSegar }) {
  const baris = (grn.lines || []).filter((l) => !l.is_non_stock && l.decision === "accept" && l.target);
  const [no, setNo] = useState(baris[0]?.line_no);
  const [f, setF] = useState(KOSONG);
  const [urut, setUrut] = useState(null);
  const [sibuk, setSibuk] = useState(false);
  const [rolls, setRolls] = useState([]);
  const { options } = useDomainEnums();
  const l = baris.find((x) => x.line_no === no) || baris[0];
  const niat = useIntentKey(`grn-${grn.id}-${l?.line_no}`);
  const muatRoll = useCallback(() => grnApi.rolls(grn.id).then(setRolls).catch(() => {}), [grn.id]);
  useEffect(() => { muatRoll(); }, [muatRoll, grn.version]);
  const tercatat = (r) => ({ teks: `${r?.roll?.roll_no || "Roll"} tercatat`, rinci: `${formatQty(r?.roll?.length_initial)} ${r?.roll?.unit || ""}`.trim() });
  const antreIni = (it) => (String(it.url).includes(`${GRN}/${grn.id}/lines/`) ? it.data?.raw : "");
  const pindai = usePindai({
    cocokAntre: antreIni,
    kirim: (kode, { jawaban, baris: n = l.line_no } = {}) => ({ url: `${GRN}/${grn.id}/lines/${n}/scan-label`, data: { raw: kode, ...jawaban }, label: `Hitung roll ${l.target.product_name || ""} ${kode}`.trim(), pt: grn.entity_id }),
    berhasil: (r, _kode, asal) => { onUbah(r.grn); return asal?.jawaban?.roll_tadi ? { ...tercatat(r), teks: `Label dilekatkan ke ${r.roll.roll_no}` } : tercatat(r); },
    gagal: (e, kode, asal) => {
      const c = e.response?.data?.detail?.code;
      if (c === "DUPLICATE") return { jenis: "ganda", teks: "Roll ini sudah dihitung" };
      if (c !== KODE_ROLL_TADI) return { jenis: "gagal", teks: errText(e, "Belum tercatat. Coba lagi."), rinci: kode };
      const n = asal?.baris || l.line_no;
      tanyaRollTadi(e).then((jawaban) => jawaban && pindai.terima(kode, { jawaban, baris: n }));
      return { jenis: "ganda", teks: "Belum dicatat", rinci: errText(e) };
    },
  });
  const { hasil, setHasil } = pindai;
  // Pindaian yang tadi antre baru terkirim dan servernya bertanya: ditanyakan sekali di sini; ditutup = tetap di antrean, bisa dijawab lewat tombolnya.
  const perluJawab = useAntrean().filter((it) => milikSaya(it) && antreIni(it) && jawabanLabel(it).length);
  const sudahTanya = useRef(new Set());
  const tanyaAntre = async (it) => {
    sudahTanya.current.add(it.key);
    const isi = await pilihRoll(`Label ${it.data.raw}. ${it.galat.detail}`, jawabanLabel(it));
    if (isi) jawabLabel(it, isi);
  };
  useEffect(() => { perluJawab.filter((it) => !sudahTanya.current.has(it.key)).forEach(tanyaAntre); });
  const menunggu = pindai.antre.length;
  const antreLalu = useRef(0);
  useEffect(() => { if (menunggu < antreLalu.current) onSegar(); antreLalu.current = menunggu; }, [menunggu, onSegar]);
  if (!l) return <p className="notice-bar" data-testid="hp-sj-tanpa-baris">Belum ada barang yang ditetapkan untuk dihitung.</p>;
  const t = l.target;
  const sisa = l.role === "byproduct";
  const satuan = [t.unit, t.base_unit].find((u) => u && u.toLowerCase() !== "kg") || "";
  const jalan = async (fn, kalimat) => {
    setSibuk(true);
    try { const r = await fn(); onUbah(r?.grn || r); setHasil(kalimat ? { jenis: "cocok", ...kalimat(r) } : null); return true; }
    catch (e) { setHasil({ jenis: "gagal", teks: errText(e, "Belum tercatat. Coba lagi.") }); return false; }
    finally { setSibuk(false); }
  };
  const tambah = async () => {
    const isi = { length: parseDecimal(f.panjang) || 0, length_unit: sisa ? "" : satuan, weight_kg: parseDecimal(f.kg) || 0, lot: f.lot, grade: f.grade, expected_seq: urut };
    const kirim = (roll) => niat.send({ roll }, (k) => grnApi.post(grn.id, `lines/${l.line_no}/rolls`, roll, k));
    const kalimat = (r) => (r?.roll?.ukur_dilekatkan ? { ...tercatat(r), teks: `Hasil ukur dipakai untuk ${r.roll.roll_no}` } : tercatat(r));
    if (await jalan(() => kirimSambilTanya(kirim, isi), kalimat)) { setF((x) => ({ ...x, panjang: "", kg: "" })); setUrut(null); }
  };
  const milik = rolls.filter((r) => r.grn_line_no === l.line_no);
  const total = baris.reduce((s, x) => s + (x.counted?.rolls || 0), 0);
  const selesai = async () => {
    if (await askConfirm({ title: "Selesai menghitung?", message: `${total} roll dihitung. Sesudah ini jumlahnya dicocokkan dengan surat jalan.`, confirmLabel: "Selesai hitung" })) {
      jalan(() => selesaiGrn(grn, onUbah));
    }
  };
  return (
    <>
      {t.type === "po_task" && <KotakPindai testId="hp-sj-pindai" label="Pindai label pemasok" placeholder="Pindai label pemasok" terus onKode={(kode) => pindai.terima(kode)} sibuk={sibuk || pindai.sibuk}
        hasil={perluJawab.length ? { jenis: "ganda", teks: `${perluJawab.length} label belum dicatat`, rinci: "Jawab dulu: roll yang tadi, atau roll lain." } : hasil} />}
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
              {["receiving", "makloon"].includes(r.status) && <IconButton icon={Undo2} label={`Batalkan ${r.roll_no || "roll"}`} onClick={() => jalan(() => grnApi.batalkanRoll(grn.id, r.id))} testId={`hp-sj-batal-${r.id}`} />}
            </div>))}
        </div>
      )}
      {menunggu > 0 && <p className="notice-bar" data-testid="hp-sj-antre">{menunggu} roll belum terkirim dari HP ini. Selesai hitung sesudah semuanya terkirim.</p>}
      {perluJawab.length > 0 && <Button jenis="utama" className="btn-touch w-full justify-center" onClick={() => tanyaAntre(perluJawab[0])} testId="hp-sj-jawab">Jawab {perluJawab.length} label</Button>}
      <TombolBawah testId="hp-sj-hitung-bawah"><Button jenis="utama" className="btn-touch btn-primary-cta" disabled={!total || menunggu > 0} sibuk={sibuk} onClick={selesai} testId="hp-sj-selesai-hitung">Selesai hitung {total} roll</Button></TombolBawah>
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
  const segarkan = useCallback(() => { muatUlang({ quiet: true }); }, [muatUlang]);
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
            {g.status === "counting" && (izin("count") ? <Hitung grn={g} onUbah={(x) => { if (x?.id) setBaru(x); }} onSegar={segarkan} /> : <p className="notice-bar">Sedang dihitung petugas gudang.</p>)}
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
