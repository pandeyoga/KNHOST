/**
 * Jendela "Taruh di rak": satu roll ke satu rak, atau banyak roll sekaligus ke satu atau beberapa rak. Saran rak langsung dimuat, kelayakan rak yang dipilih
 * diperiksa server, dan rak penuh hanya bisa dilewati dengan alasan oleh yang berizin. Banyak roll dibagi menurut urutan nomornya; tiap rak menyebut roll mana
 * saja yang masuk ke sana. `binOptions` = [{ value, label, kode, batas, roll }].
 */
import { useEffect, useMemo, useState } from "react";
import { Check, X } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import ErrorNotice from "../../../components/ErrorNotice";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { q } from "./locUtils";
import { bagiRata, bagiRoll, dilihatSekarang, rakBerubah, taruhKeBeberapa, taruhRoll, urutRoll } from "./taruhRoll";
import useHasilTaruh from "./useHasilTaruh";

const tempatKosong = (o) => (o?.batas ? Math.max(0, o.batas - (o.roll || 0)) : null);
const rentang = (rolls) => (!rolls.length ? "belum ada roll" : rolls.length === 1 ? rolls[0].roll_no : rolls.length === 2 ? `${rolls[0].roll_no} dan ${rolls[1].roll_no}` : `${rolls[0].roll_no} sampai ${rolls[rolls.length - 1].roll_no}`);

export default function PutawayPopup({ roll, rolls, binOptions, canOverride, onClose, onDone }) {
  const semua = useMemo(() => urutRoll(rolls || [roll]), [rolls, roll]);
  const [sisa, setSisa] = useState(semua);          // yang belum ditaruh; berkurang bila sebagian sudah berhasil
  const acuan = sisa[0];
  const [tujuan, setTujuan] = useState([]);         // [{ bin, n, tetap? }]; satu roll = satu tujuan
  const [sugg, setSugg] = useState(null);
  const [periksa, setPeriksa] = useState({});       // hasil pemeriksaan server per rak
  const [err, setErr] = useState("");
  const [capFull, setCapFull] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [gagal, setGagal] = useState([]);          // yang belum ditaruh pada percobaan terakhir, beserta sebabnya
  const hilang = useHasilTaruh();
  const [maju, setMaju] = useState(0);              // roll yang sudah dikerjakan selama menyimpan
  const banyak = sisa.length > 1;
  const opsi = useMemo(() => Object.fromEntries(binOptions.map((o) => [o.value, o])), [binOptions]);
  const kode = (b) => opsi[b]?.kode || periksa[b]?.bin_code || "rak itu";

  useEffect(() => {
    axios.get(`${API}/inventory/putaway/suggest`, { params: { roll_id: semua[0].id } }).then((r) => setSugg(r.data))
      .catch((e) => { setSugg({ suggestions: [], valid_count: 0 }); setErr(apiErrorText(e, "Saran raknya belum bisa dimuat. Pilih raknya sendiri, atau coba lagi.")); });
  }, [semua]);

  const terbagi = tujuan.reduce((t, x) => t + (Number(x.n) || 0), 0), belum = sisa.length - terbagi;
  const pick = async (b) => {
    if (!b) return;
    setCapFull(false); setErr(""); setGagal([]);
    const rata = (s) => bagiRata(sisa.length, s, (x) => tempatKosong(opsi[x]));
    if (banyak && tujuan.some((t) => t.bin === b)) { setTujuan((s) => rata(s.filter((t) => t.bin !== b))); return; }   // ditekan lagi = batal memakai rak itu
    setTujuan((s) => (banyak ? rata([...s, { bin: b, n: 0 }]) : [{ bin: b, n: 1 }]));
    try {
      const { data } = await axios.get(`${API}/inventory/putaway/evaluate`, { params: { roll_id: acuan.id, bin: b } });
      setPeriksa((s) => ({ ...s, [b]: data }));
    } catch (e) { setErr(apiErrorText(e, "Raknya belum bisa diperiksa. Coba lagi.")); }
  };
  const selesai = () => {
    notifySuccess(semua.length > 1 ? `${semua.length} roll ditaruh` : "Roll ditaruh", tujuan.length > 1 ? `Terbagi di ${tujuan.map((t) => kode(t.bin)).join(", ")}.` : `${semua.length > 1 ? "Semuanya" : semua[0].roll_no} sudah tercatat di ${kode(tujuan[0].bin)}.`);
    onDone?.();
  };
  const taruhSatu = async (dilihat) => {
    setBusy(true); setErr(""); setGagal([]); setMaju(0);
    const h = await taruhRoll(sisa, tujuan[0].bin, { alasan: capFull ? reason : "", dilihat });
    if (hilang(h.berhasil.length, h.gagal, kode(tujuan[0].bin))) return;
    setBusy(false);
    if (!h.gagal.length) { selesai(); return; }
    const g = h.gagal[0];
    if (g.kode === "RAK_BERUBAH") {   // orang lain baru menaruhnya: yang memegang kainnya boleh memutuskan
      if (await askConfirm({ title: `Tetap taruh ${acuan.roll_no} di ${kode(tujuan[0].bin)}?`, message: g.pesan, confirmLabel: "Tetap taruh", cancelLabel: "Jangan dipindah" })) await taruhSatu({ [acuan.id]: g.detail.bin_id || "" });
      return;
    }
    setCapFull(g.kode === "BIN_CAPACITY_FULL"); setErr(g.pesan);
  };
  // Sebagian boleh gagal: yang sudah ditaruh tidak pernah dikirim lagi, dan jendelanya tinggal menawarkan sisanya.
  const proses = async (bagian, tanpaRak, { dilihat, tetapGagal = [] } = {}) => {
    setBusy(true); setErr(""); setGagal([]); setMaju(0);
    const h = await taruhKeBeberapa(bagian, { alasan: capFull ? reason : "", dilihat, kabar: setMaju });
    const belumJadi = [...tetapGagal, ...h.gagal];
    if (hilang(h.berhasil.length, belumJadi, bagian.map((b) => kode(b.bin)).join(", "))) return;
    setBusy(false);
    if (!belumJadi.length && !tanpaRak.length) { selesai(); return; }
    setSisa([...belumJadi.map((g) => g.roll), ...tanpaRak]);   // yang gagal tetap di rak tujuannya, supaya bisa langsung diulang
    setTujuan([...new Set(belumJadi.map((g) => g.bin))].map((bin) => ({ bin, n: belumJadi.filter((g) => g.bin === bin).length, tetap: true })));
    setCapFull(belumJadi.length > 0 && belumJadi.every((g) => g.kode === "BIN_CAPACITY_FULL"));
    setGagal(belumJadi);
    const awal = h.berhasil.length ? `${h.berhasil.length} roll sudah ditaruh, ${belumJadi.length + tanpaRak.length} belum. ` : "";
    setErr(belumJadi.length ? `${awal}${belumJadi[0].pesan}` : `${awal}Pilih rak untuk sisanya.`);
  };
  const taruhBanyak = () => {
    // Urutannya mengikuti rak: yang gagal sebelumnya dikelompokkan per rak, jadi tiap roll tetap ke rak tujuannya.
    const urut = gagal.length ? [...tujuan.flatMap((t) => gagal.filter((g) => g.bin === t.bin).map((g) => g.roll)), ...sisa.filter((r) => !gagal.some((g) => g.roll.id === r.id))] : sisa;
    return proses(bagiRoll(urut, tujuan), urut.slice(terbagi));
  };
  const berubah = rakBerubah(gagal);
  const tetapTaruh = () => {
    const idGagal = new Set(gagal.map((g) => g.roll.id));
    return proses([...new Set(berubah.map((g) => g.bin))].map((bin) => ({ bin, rolls: berubah.filter((g) => g.bin === bin).map((g) => g.roll) })), sisa.filter((r) => !idGagal.has(r.id)),
      { dilihat: dilihatSekarang(berubah), tetapGagal: gagal.filter((g) => g.kode !== "RAK_BERUBAH") });
  };
  const tutup = () => (sisa.length < semua.length ? onDone?.() : onClose());

  const larang = tujuan.map((t) => periksa[t.bin]).find((c) => c?.blocks?.length > 0);
  const override = capFull && canOverride;
  const siap = tujuan.length > 0 && !larang && (banyak ? terbagi > 0 && belum >= 0 : acuan.ready !== false) && (!override || reason.trim().length >= 5);
  const bagian = bagiRoll(sisa, tujuan);
  return (
    <DetailPopup open onClose={tutup} testId="lp-put" maxWidth="max-w-xl" busy={busy} dirty={banyak && tujuan.length > 0} title={banyak ? `Taruh ${sisa.length} roll di rak` : `Taruh ${acuan.roll_no} di rak`}
      subtitle={banyak ? rentang(sisa) : [acuan.product_name || acuan.sku, `${q(acuan.length_remaining)} ${acuan.unit || ""}`, acuan.bin_code && `sekarang di ${acuan.bin_code}`].filter(Boolean).join(", ")}
      footer={({ tutup: batal }) => (
        <>
          {busy && banyak && <span className="mr-auto text-fs-13 text-kn-text-2" role="status" data-testid="lp-put-maju">{formatQty(maju)} dari {formatQty(terbagi)} roll ditaruh</span>}
          <Button onClick={sisa.length < semua.length ? tutup : batal} disabled={busy}>{sisa.length < semua.length ? "Tutup" : "Batal"}</Button>
          <Button jenis={override ? "bahaya" : "utama"} testId={override ? "lp-override-submit" : "lp-assign"} disabled={!siap} sibuk={busy} onClick={() => (banyak ? taruhBanyak() : taruhSatu())}>
            {override ? "Taruh walau penuh" : banyak ? `Taruh ${formatQty(Math.max(0, Math.min(terbagi, sisa.length)) || sisa.length)} roll` : "Taruh di rak"}</Button>
        </>
      )}>
      <div className="space-y-3 text-fs-13">
        <label className="block">
          <span className="field-label">{banyak ? "Rak tujuan, boleh lebih dari satu" : "Rak tujuan"}</span>
          <KNSelect data-testid="lp-bin-select" value={banyak ? "" : tujuan[0]?.bin || ""} onValueChange={pick} options={binOptions.filter((o) => o.value !== acuan.bin_id && !(banyak && tujuan.some((t) => t.bin === o.value)))} searchable
            aria-label={banyak ? "Tambah rak tujuan" : `Rak tujuan ${acuan.roll_no}`} className="field w-full" placeholder={banyak && tujuan.length ? "Tambah rak lain" : "Pilih atau pindai rak"} />
        </label>
        {banyak && tujuan.length > 0 && (
          <ul className="divide-y divide-kn-divider rounded-lg border border-kn-divider" data-testid="lp-bagi">
            {tujuan.map((t, i) => {
              const kosong = tempatKosong(opsi[t.bin]);
              return (
                <li key={t.bin} className="flex items-center gap-2.5 px-3 py-2" data-testid={`lp-bagi-${t.bin}`}>
                  <span className="min-w-0 flex-1"><b className="block font-mono">{kode(t.bin)}</b><span className="block truncate text-fs-12 text-kn-text-2">{rentang(bagian[i].rolls)}</span></span>
                  <span className={`text-fs-12 ${kosong != null && Number(t.n) > kosong ? "text-kn-warning-text" : "text-kn-text-2"}`}>{kosong == null ? "tanpa batas" : `sisa ${formatQty(kosong)} tempat`}</span>
                  <input type="number" min="0" inputMode="numeric" className="field !w-20 text-right" aria-label={`Banyak roll di ${kode(t.bin)}`} data-testid={`lp-bagi-n-${t.bin}`} value={t.n}
                    onChange={(e) => setTujuan((s) => s.map((x) => (x.bin === t.bin ? { ...x, tetap: true, n: e.target.value === "" ? "" : Math.max(0, parseInt(e.target.value, 10) || 0) } : x)))} />
                  <span>roll</span>
                  <IconButton kecil icon={X} label={`Tidak jadi di ${kode(t.bin)}`} testId={`lp-bagi-hapus-${t.bin}`} onClick={() => pick(t.bin)} />
                </li>);
            })}
          </ul>
        )}
        {banyak && tujuan.length > 0 && belum !== 0 && (
          <p className="text-kn-warning-text" role="status" data-testid="lp-bagi-sisa">{belum > 0 ? `${formatQty(belum)} roll belum kebagian rak. Tambah rak lain, atau taruh sisanya nanti.` : `Kelebihan ${formatQty(-belum)}: rollnya hanya ${formatQty(sisa.length)}.`}</p>)}
        {!sugg ? <LoadingLine text="Mencari rak yang cocok" testId="lp-suggest-loading" /> : (
          <div data-testid="lp-suggestions">
            <p className="mb-1 text-kn-text-2">
              {sugg.suggestions.length ? `Saran, ${formatQty(sugg.valid_count)} rak cocok dan masih ada tempatnya:`
                : (sugg.warehouse_blocks || [])[0] || "Tidak ada rak yang cocok dan masih ada tempatnya."}
            </p>
            <div className="grid gap-1.5">
              {sugg.suggestions.map((s) => {
                const dipakai = tujuan.some((t) => t.bin === s.bin_id);
                return (
                  <Button key={s.bin_id} testId={`lp-suggestion-${s.bin_code}`} onClick={() => pick(s.bin_id)} aria-pressed={dipakai} icon={dipakai ? Check : null} title={s.path}
                    className="!h-auto !justify-start !whitespace-normal text-left">
                    <span className="font-mono">{s.bin_code}</span>
                    <span className="font-normal text-kn-text-2">{s.reason}{s.capacity_rolls ? `, sisa ${tempatKosong(opsi[s.bin_id]) ?? s.free_rolls} tempat` : ""}</span>
                  </Button>);
              })}
            </div>
          </div>
        )}
        {larang && <p className="notice-bar danger !m-0" role="alert" data-testid="lp-check">{larang.bin_code || "Rak itu"}: {larang.blocks.join(", ")}</p>}
        {err && <ErrorNotice message={err} testId="lp-put-galat" />}
        {banyak && berubah.length > 0 && !busy && <Button testId="lp-tetap-taruh" onClick={tetapTaruh}>Tetap taruh {formatQty(berubah.length)} roll yang tercatat di tempat lain</Button>}
        {gagal.length > 1 && !capFull && (
          <ul className="space-y-1 text-kn-danger-text" data-testid="lp-put-gagal">
            {gagal.slice(0, 8).map((g) => <li key={g.roll.id}><b>{g.roll.roll_no}</b>: {g.pesan}</li>)}
            {gagal.length > 8 && <li>dan {gagal.length - 8} roll lagi.</li>}
          </ul>
        )}
        {capFull && !canOverride && <p className="text-kn-text-2">Pilih rak lain, atau minta Admin Gudang menaruhnya dengan alasan.</p>}
        {override && (
          <label className="block" data-testid="lp-override">
            <span className="field-label">Alasan melebihi batas isi (wajib, tercatat)</span>
            <input value={reason} onChange={(e) => setReason(e.target.value)} data-testid="lp-override-reason" className="field w-full" />
          </label>
        )}
      </div>
    </DetailPopup>
  );
}
