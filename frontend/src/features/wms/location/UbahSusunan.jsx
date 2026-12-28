/**
 * Mengubah susunan gudang lewat jendela (T-40): tambah rak, isi batas, ubah baris, rak, atau satu kotak. Alamatnya baris dan nomor rak (A-01); tingkat dan kotak
 * hanya bila raknya memang dibagi-bagi. Layar sehari-hari tetap untuk dilihat. Menyimpan lewat satu pintu (`useSusunan`); rak yang berisi atau dipakai tugas
 * ditolak dihapus oleh server.
 */
import { useMemo, useRef, useState } from "react";
import { Plus, Trash2 } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import { askConfirm } from "../../../services/confirmService";
import { formatQty } from "../../../utils/formatters";
import { Centang } from "../formParts";
import NodeRulesEditor from "./NodeRulesEditor";
import { uid } from "./locUtils";
import { namaPendek } from "./denah";
import { awalanKode, bagian, buatRak, kodeBerikut, kodeBin, kunciKode, namaBerikut, rapikanKode } from "./susunan";

const ZONA_BARU = "__baru__";
const BATAS_BIN = 2000;   // satu kali tambah
const salin = (x) => JSON.parse(JSON.stringify(x));
const bulat = (v, maks = 999) => Math.min(maks, Math.max(0, parseInt(v, 10) || 0));

function Isian({ label, ket, children }) {
  return <label className="block min-w-0"><span className="field-label">{label}</span>{children}{ket && <span className="mt-1 block text-fs-12 text-kn-text-2">{ket}</span>}</label>;
}
/** Bilangan bulat: banyak rak, tingkat, kotak, dan batas isi dalam roll. */
function Bulat({ nilai, onUbah, testId, satuan, kosong = "", className = "" }) {
  return (
    <span className={`flex items-center gap-1.5 ${className}`}>
      <input type="number" min="0" inputMode="numeric" value={nilai ?? ""} placeholder={kosong} data-testid={testId} onChange={(e) => onUbah(e.target.value === "" ? "" : bulat(e.target.value))}
        className="field w-full min-w-0 text-right" />
      {satuan && <span className="shrink-0 text-kn-text-2">{satuan}</span>}
    </span>
  );
}
const pilihTingkat = (zones) => zones.flatMap((z) => z.racks.flatMap((r) => r.levels.map((l) => ({ value: l.id, label: `${z.name}, ${r.name}, ${l.name}`, zona: z.id, lemari: r.id }))));

/** Rak terakhir menurut nomornya di satu baris. */
const rakTerakhir = (z) => [...(z?.racks || [])].sort((a, b) => a.name.localeCompare(b.name, "id", { numeric: true })).pop();
const huruf = (n) => String.fromCharCode(65 + Math.min(n, 25));

export function TambahRak({ zones, zonaAwal, susunan, onClose, onJadi }) {
  const [zona, setZona] = useState(zonaAwal || zones[0]?.id || ZONA_BARU);
  const namaBaru = `Baris ${huruf(zones.length)}`;
  const usul = (id) => {   // melanjutkan nomor terakhir di baris itu, dan mengikuti bentuk raknya
    const z = zones.find((x) => x.id === id), c = rakTerakhir(z), bins = c?.levels.flatMap((l) => l.bins) || [];
    return { kode: c ? namaBerikut(namaPendek(c.name)) : `${awalanKode(z ? z.name : namaBaru)}-01`, contoh: c?.name || "", batas: bins[0]?.capacity_rolls || "",
      dibagi: bins.length > 1, tingkat: bins.length > 1 ? c.levels.length : 4, kotak: bins.length > 1 ? Math.max(1, ...c.levels.map((l) => l.bins.length)) : 5 };
  };
  const [f, setF] = useState(() => ({ ...usul(zona), banyak: zones.find((z) => z.id === zona)?.racks.length ? 1 : 10, namaZona: namaBaru }));
  const set = (k) => (v) => setF((s) => ({ ...s, [k]: v, ...(k === "namaZona" && s.kode === `${awalanKode(s.namaZona)}-01` && awalanKode(v) ? { kode: `${awalanKode(v)}-01` } : {}) }));
  const isian = { kode: f.kode.trim(), contoh: f.contoh, banyak: bulat(f.banyak, 400), tingkat: f.dibagi ? bulat(f.tingkat, 50) : 0, kotak: bulat(f.kotak, 200), batas: bulat(f.batas) || null };
  const jumlah = isian.banyak * (f.dibagi ? isian.tingkat * isian.kotak : 1);
  const baru = useMemo(() => (jumlah > 0 && jumlah <= BATAS_BIN && isian.kode ? buatRak(isian) : []), [JSON.stringify(isian), jumlah]);   // eslint-disable-line react-hooks/exhaustive-deps
  const kode = kodeBin(baru);
  const ada = useMemo(() => new Set(zones.flatMap((z) => kodeBin(z.racks)).map(kunciKode)), [zones]);
  const kembar = kode.filter((k) => ada.has(kunciKode(k)));
  const simpan = async () => {
    const idZona = zona === ZONA_BARU ? uid("zone") : zona;
    const ok = await susunan.simpan((n) => {
      if (zona === ZONA_BARU) n.push({ id: idZona, name: f.namaZona.trim(), function: "", rules: {}, racks: baru });
      else {
        const z = bagian(n, idZona);
        if (!z) return "Baris ini sudah dihapus orang lain. Pilih baris lain.";
        z.racks.push(...baru);
      }
      return undefined;
    }, { kabar: `${formatQty(baru.length)} rak ditambahkan` });
    if (ok) onJadi({ zona: idZona, ...(baru.length === 1 ? { lemari: baru[0].id } : {}) });
  };
  return (
    <FormModal open onClose={onClose} testId="lp-tambah" size="md" title="Tambah rak" subtitle="Alamat rak = baris dan nomornya, misalnya A-01. Nomornya berurutan sendiri."
      onSubmit={simpan} submitLabel={baru.length ? `Buat ${formatQty(baru.length)} rak` : "Buat rak"} busy={susunan.sibuk} error={susunan.galat}
      submitDisabled={!kode.length || kembar.length > 0 || (zona === ZONA_BARU && !f.namaZona.trim())}>
      <div className="grid grid-cols-1 gap-3 text-fs-13 sm:grid-cols-6">
        <div className="sm:col-span-3"><Isian label="Baris">
          <KNSelect data-testid="lp-tambah-zona" value={zona} onValueChange={(v) => { setZona(v); setF((s) => ({ ...s, ...usul(v), banyak: zones.find((z) => z.id === v)?.racks.length ? 1 : 10 })); }} className="field w-full"
            options={[...zones.map((z) => ({ value: z.id, label: z.name })), { value: ZONA_BARU, label: "Baris baru" }]} />
        </Isian></div>
        {zona === ZONA_BARU && <div className="sm:col-span-3"><Isian label="Nama baris baru"><input className="field w-full" value={f.namaZona} data-testid="lp-tambah-nama-zona" onChange={(e) => set("namaZona")(e.target.value)} /></Isian></div>}
        <div className="sm:col-span-3"><Isian label="Nomor rak pertama" ket={f.contoh ? `Sesudah ${f.contoh}` : ""}><input className="field w-full font-mono" value={f.kode} data-testid="lp-tambah-kode" onChange={(e) => set("kode")(e.target.value.toUpperCase().replace(/[^A-Z0-9./-]/g, ""))} /></Isian></div>
        <div className="sm:col-span-3"><Isian label="Berapa rak"><Bulat nilai={f.banyak} onUbah={set("banyak")} testId="lp-tambah-banyak" satuan="rak" /></Isian></div>
        <div className="sm:col-span-3"><Isian label={f.dibagi ? "Batas isi tiap kotak" : "Batas isi tiap rak"}><Bulat nilai={f.batas} onUbah={set("batas")} testId="lp-tambah-batas" satuan="roll" kosong="tanpa batas" /></Isian></div>
        <div className="flex items-end sm:col-span-6"><Centang label="Raknya bertingkat, dan tiap tingkat punya alamat sendiri" checked={f.dibagi} onChange={(e) => set("dibagi")(e.target.checked)} testId="lp-tambah-dibagi" /></div>
        {f.dibagi && <div className="sm:col-span-3"><Isian label="Tingkat per rak"><Bulat nilai={f.tingkat} onUbah={set("tingkat")} testId="lp-tambah-tingkat" satuan="tingkat" /></Isian></div>}
        {f.dibagi && <div className="sm:col-span-3"><Isian label="Kotak per tingkat"><Bulat nilai={f.kotak} onUbah={set("kotak")} testId="lp-tambah-kotak" satuan="kotak" /></Isian></div>}
        <p className="notice-bar !m-0 sm:col-span-6" role="status" data-testid="lp-tambah-ringkas">
          {jumlah > BATAS_BIN ? `${formatQty(jumlah)} alamat terlalu banyak untuk sekali buat. Paling banyak ${formatQty(BATAS_BIN)}.`
            : kembar.length ? `Kode ${kembar.slice(0, 3).join(", ")} sudah dipakai di gudang ini. Ganti nomor rak pertamanya.`
              : kode.length ? <span>{f.dibagi ? `${formatQty(baru.length)} rak, ${formatQty(kode.length)} kotak: ` : `${formatQty(baru.length)} rak baru: `}<b className="font-mono">{kode[0]}</b>{kode.length > 1 && <> sampai <b className="font-mono">{kode[kode.length - 1]}</b></>}</span>
                : "Isi nomor rak pertama dan berapa raknya."}
        </p>
      </div>
    </FormModal>
  );
}

const sebabTetap = (j) => (j.roll ? `Masih berisi ${formatQty(j.roll)} roll. Pindahkan dulu.` : "");
function TombolHapus({ apa, jumlah, sibuk, onHapus, testId }) {
  const sebab = sebabTetap(jumlah);
  return <Button jenis="bahaya" icon={Trash2} disabled={sibuk || Boolean(sebab)} title={sebab || undefined} testId={testId} onClick={onHapus}>Hapus {apa}</Button>;
}
const Kaki = ({ hapus, sebab, susunan, bisa, onSimpan, testId }) => ({ tutup }) => (
  <>
    {hapus}{sebab && <span className="mr-auto text-fs-12 text-kn-text-2">{sebab}</span>}
    <Button onClick={tutup} disabled={susunan.sibuk} className={sebab ? "" : "ml-auto"}>Batal</Button>
    <Button jenis="utama" onClick={onSimpan} sibuk={susunan.sibuk} disabled={!bisa} testId={testId}>Simpan</Button>
  </>
);
const aturanDari = (v, zona) => ({ function: v.function, rules: v.rules, ...(zona ? { storage_form: v.storage_form || "" } : {}) });

/** Susunan saat jendela ini dibuka: pembanding di setiap simpan, juga sesudah layarnya memuat ulang diam-diam. */
const useAwal = (susunan) => useRef(susunan.dasar).current;

export function UbahZona({ zona, susunan, onClose, onHapus }) {
  const awal = useAwal(susunan);
  const [d, setD] = useState(() => salin(zona.node));
  const simpan = async () => {
    if (await susunan.simpan((n) => { Object.assign(bagian(n, zona.id), { name: d.name.trim(), ...aturanDari(d, true) }); }, { awal, sentuh: [{ id: zona.id, sendiri: true }] })) onClose();
  };
  const hapus = async () => {   // rak yang baru ditambahkan orang lain di baris ini tidak ikut terhapus tanpa terlihat
    if (!await askConfirm({ title: `Hapus ${zona.nama}?`, message: `${formatQty(zona.lemari.length)} rak di dalamnya ikut dihapus.`, confirmLabel: "Hapus baris", danger: true })) return;
    if (await susunan.simpan((n) => { n.splice(n.findIndex((z) => z.id === zona.id), 1); }, { awal, sentuh: [zona.id], kabar: `${zona.nama} dihapus` })) onHapus();
  };
  return (
    <FormModal open onClose={onClose} testId="lp-zona" size="sm" title={`Ubah ${zona.nama}`} error={susunan.galat} busy={susunan.sibuk}
      footer={Kaki({ hapus: <TombolHapus apa="baris" jumlah={zona.jumlah} sibuk={susunan.sibuk} onHapus={hapus} testId="lp-zona-hapus" />, sebab: sebabTetap(zona.jumlah), susunan, bisa: Boolean(d.name?.trim()), onSimpan: simpan, testId: "lp-zona-simpan" })}>
      <div className="space-y-3 text-fs-13">
        <Isian label="Nama baris"><input className="field w-full" value={d.name || ""} data-testid="lp-zona-nama" onChange={(e) => setD({ ...d, name: e.target.value })} /></Isian>
        <div><span className="field-label">Barang yang boleh disimpan di baris ini</span><NodeRulesEditor node={d} kind="zone" testId="lp-zona" judul={d.name} onChange={(v) => setD({ ...d, ...aturanDari(v, true) })} />
          <span className="mt-1 block text-fs-12 text-kn-text-2">Berlaku untuk semua rak di baris ini.</span></div>
      </div>
    </FormModal>
  );
}

export function UbahLemari({ lemari, zones, susunan, onClose, onHapus, onPindah }) {
  const awal = useAwal(susunan);
  const [d, setD] = useState(() => { const { pos, ...isi } = salin(lemari.node); return isi; });   // letaknya di denah diatur di Atur denah, tidak ikut dikirim dari sini
  const [zona, setZona] = useState(lemari.zona);
  const [batas, setBatas] = useState("");
  const isi = useMemo(() => Object.fromEntries(lemari.rak.flatMap((l) => l.bins.map((b) => [b.id, b.roll]))), [lemari]);
  const ubah = (fn) => setD((s) => { const n = salin(s); fn(n); return n; });
  const semua = d.levels.flatMap((l) => l.bins);
  const kosong = semua.some((b) => !(b.code || "").trim());
  const [dibagi, setDibagi] = useState(semua.length !== 1);   // rak biasa: satu alamat, tingkatnya tidak ditampilkan
  const satu = !dibagi ? d.levels.flatMap((l, li) => l.bins.map((b, bi) => ({ li, bi, b })))[0] : null;
  const ubahSatu = (isian) => ubah((n) => { Object.assign(n.levels[satu.li].bins[satu.bi], isian); });
  const simpan = async () => {
    const ok = await susunan.simpan((n) => {
      const asal = n.find((z) => z.racks.some((r) => r.id === lemari.id)), i = asal.racks.findIndex((r) => r.id === lemari.id);
      const isiBaru = { ...asal.racks[i], ...d, name: d.name.trim(), levels: d.levels.map((l) => ({ ...l, bins: l.bins.map((b) => ({ ...b, code: rapikanKode(b.code) })) })) };
      if (zona === lemari.zona) asal.racks[i] = isiBaru;
      else {
        const tuju = bagian(n, zona);
        if (!tuju) return "Baris tujuannya sudah dihapus orang lain. Pilih baris lain.";
        asal.racks.splice(i, 1); tuju.racks.push(isiBaru);
      }
      return undefined;
    }, { awal, sentuh: [lemari.id] });
    if (ok) { if (zona !== lemari.zona) onPindah(zona); onClose(); }
  };
  const hapus = async () => {
    if (!await askConfirm({ title: `Hapus ${lemari.nama}?`, message: lemari.jumlah.bin > 1 ? `${formatQty(lemari.jumlah.bin)} kotak kosong di dalamnya ikut dihapus.` : "Label raknya tidak berlaku lagi.", confirmLabel: "Hapus rak", danger: true })) return;
    if (await susunan.simpan((n) => { const z = n.find((x) => x.racks.some((r) => r.id === lemari.id)); z.racks.splice(z.racks.findIndex((r) => r.id === lemari.id), 1); }, { awal, sentuh: [lemari.id], kabar: `${lemari.nama} dihapus` })) onHapus();
  };
  return (
    <FormModal open onClose={onClose} testId="lp-lemari" size={dibagi ? "lg" : "md"} title={`Ubah ${lemari.nama}`} error={susunan.galat} busy={susunan.sibuk}
      footer={Kaki({ hapus: <TombolHapus apa="rak" jumlah={lemari.jumlah} sibuk={susunan.sibuk} onHapus={hapus} testId="lp-lemari-hapus" />, sebab: sebabTetap(lemari.jumlah), susunan, bisa: Boolean(d.name?.trim()) && !kosong, onSimpan: simpan, testId: "lp-lemari-simpan" })}>
      <div className="space-y-4 text-fs-13">
        <div className={`grid grid-cols-1 gap-3 ${dibagi ? "sm:grid-cols-3" : "sm:grid-cols-2"}`}>
          <Isian label="Nama rak"><input className="field w-full" value={d.name || ""} data-testid="lp-lemari-nama" onChange={(e) => setD({ ...d, name: e.target.value })} /></Isian>
          <Isian label="Baris"><KNSelect data-testid="lp-lemari-zona" value={zona} onValueChange={setZona} className="field w-full" options={zones.map((z) => ({ value: z.id, label: z.name }))} /></Isian>
          {satu && <Isian label="Kode di label" ket={satu.b.code !== lemari.rak[satu.li]?.bins[satu.bi]?.kode ? "Cetak ulang labelnya sesudah disimpan." : ""}>
            <input className="field w-full font-mono" value={satu.b.code || ""} data-testid="lp-lemari-kode" onChange={(e) => ubahSatu({ code: e.target.value })} /></Isian>}
          {satu && <Isian label="Batas isi"><Bulat nilai={satu.b.capacity_rolls || ""} onUbah={(v) => ubahSatu({ capacity_rolls: v || null })} testId="lp-lemari-batas-satu" satuan="roll" kosong="tanpa batas" /></Isian>}
          {dibagi && <Isian label="Batas isi semua kotak">
            <span className="flex gap-1.5">
              <Bulat nilai={batas} onUbah={setBatas} testId="lp-lemari-batas" satuan="roll" kosong="tanpa batas" className="flex-1" />
              <Button testId="lp-lemari-batas-pasang" onClick={() => ubah((n) => n.levels.forEach((l) => l.bins.forEach((b) => { b.capacity_rolls = bulat(batas) || null; })))}>Pasang</Button>
            </span>
          </Isian>}
        </div>
        <div><span className="field-label">Barang yang boleh disimpan di rak ini</span><NodeRulesEditor node={d} kind="rack" testId="lp-lemari" judul={d.name} onChange={(v) => setD({ ...d, ...aturanDari(v) })} /></div>
        {!dibagi && <Button jenis="teks" testId="lp-lemari-dibagi" onClick={() => setDibagi(true)}>Bagi rak ini menjadi beberapa tingkat</Button>}
        {dibagi && d.levels.map((l, li) => (
          <section key={l.id} className="kn-bagian" data-testid={`lp-rak-${li}`}>
            <div className="kn-bagian-kepala !flex-wrap">
              <span className="flex min-w-0 flex-1 items-center gap-2"><input className="field !w-40" aria-label="Nama tingkat" value={l.name || ""} data-testid={`lp-rak-${li}-nama`} onChange={(e) => ubah((n) => { n.levels[li].name = e.target.value; })} />
                <NodeRulesEditor node={l} kind="level" testId={`lp-rak-${li}`} judul={l.name} onChange={(v) => ubah((n) => { Object.assign(n.levels[li], aturanDari(v)); })} /></span>
              <Button kecil icon={Plus} testId={`lp-rak-${li}-bin`} onClick={() => ubah((n) => { n.levels[li].bins.push({ id: uid("bin"), code: kodeBerikut(n.levels[li].bins, `${namaPendek(d.name).toUpperCase()}-L${li + 1}`), capacity_rolls: n.levels[li].bins.slice(-1)[0]?.capacity_rolls || null, function: "", rules: {} }); })}>Tambah kotak</Button>
              <IconButton kecil icon={Trash2} label={l.bins.some((b) => isi[b.id]) ? `${l.name} masih berisi roll` : `Hapus ${l.name}`} disabled={l.bins.some((b) => isi[b.id])} testId={`lp-rak-${li}-hapus`} onClick={() => ubah((n) => { n.levels.splice(li, 1); })} />
            </div>
            <ResponsiveTable testId={`lp-rak-${li}-tabel`} rows={l.bins} halaman={false} kolomPemilik={false} aksiKosong={false} empty={`Belum ada kotak di ${l.name}.`} actionsHeader=""
              columns={[
                { key: "code", header: "Kode kotak", mobile: "title", render: (b, bi) => <input className="field !w-40 font-mono" aria-label="Kode kotak" value={b.code || ""} data-testid={`lp-bin-${b.id}-code`} onChange={(e) => ubah((n) => { n.levels[li].bins[bi].code = e.target.value; })} /> },
                { key: "batas", header: "Batas isi", render: (b, bi) => <Bulat nilai={b.capacity_rolls || ""} testId={`lp-bin-${b.id}-capacity`} satuan="roll" kosong="tanpa batas" className="!w-40" onUbah={(v) => ubah((n) => { n.levels[li].bins[bi].capacity_rolls = v || null; })} /> },
                { key: "isi", header: "Isi sekarang", align: "right", render: (b) => (isi[b.id] ? `${formatQty(isi[b.id])} roll` : "kosong") },
              ]}
              actions={(b) => <IconButton kecil icon={Trash2} disabled={Boolean(isi[b.id])} label={isi[b.id] ? `Kotak ${b.code} masih berisi roll` : `Hapus kotak ${b.code}`} testId={`lp-bin-${b.id}-delete`} onClick={() => ubah((n) => { n.levels[li].bins = n.levels[li].bins.filter((x) => x.id !== b.id); })} />} />
          </section>
        ))}
        {dibagi && <Button icon={Plus} testId="lp-lemari-tambah-rak" onClick={() => ubah((n) => { n.levels.push({ id: uid("level"), name: n.levels.length ? namaBerikut(n.levels[n.levels.length - 1].name) : "Tingkat 1", function: "", rules: {}, bins: [] }); })}>Tambah tingkat</Button>}
      </div>
    </FormModal>
  );
}

/** Batas isi untuk satu rak, satu baris, atau seluruh gudang sekaligus. Bawaannya hanya yang belum punya batas, supaya yang sudah diatur (juga oleh orang lain barusan) tidak tertimpa. */
export function IsiBatas({ tujuan, zones, susunan, onClose }) {
  const awal = useAwal(susunan);
  const [batas, setBatas] = useState("");
  const [timpa, setTimpa] = useState(false);
  const j = tujuan.jumlah, kena = timpa ? j.bin : j.tanpaBatas, kata = tujuan.kotak ? "kotak" : "rak";
  const simpan = async () => {
    const ok = await susunan.simpan((n) => {
      const x = tujuan.id ? bagian(n, tujuan.id) : { racks: n.flatMap((z) => z.racks) };
      if (!x) return "Bagian ini sudah dihapus orang lain. Tutup jendela ini, lalu lihat susunan terbarunya.";
      (x.racks || [x]).forEach((r) => r.levels.forEach((l) => l.bins.forEach((b) => { if (timpa || !b.capacity_rolls) b.capacity_rolls = bulat(batas); })));
      return undefined;
    }, { awal, sentuh: !timpa ? [] : tujuan.id ? [tujuan.id] : zones.map((z) => z.id), kabar: `Batas isi ${formatQty(kena)} ${kata} tersimpan` });
    if (ok) onClose();
  };
  return (
    <FormModal open onClose={onClose} testId="lp-batas" size="sm" title={`Batas isi ${tujuan.nama}`} subtitle={`Paling banyak berapa roll di satu ${kata}. Dengan batas ini sisa tempatnya terhitung.`}
      onSubmit={simpan} submitLabel="Simpan batas" submitDisabled={!(bulat(batas) > 0) || !kena} busy={susunan.sibuk} error={susunan.galat}>
      <div className="space-y-3 text-fs-13">
        <Isian label={`Batas isi tiap ${kata}`}><Bulat nilai={batas} onUbah={setBatas} testId="lp-batas-nilai" satuan="roll" /></Isian>
        {j.tanpaBatas < j.bin && <Centang label={`Ganti juga ${formatQty(j.bin - j.tanpaBatas)} ${kata} yang sudah punya batas`} checked={timpa} onChange={(e) => setTimpa(e.target.checked)} testId="lp-batas-timpa" />}
        <p className="text-kn-text-2" data-testid="lp-batas-ringkas">Berlaku untuk {formatQty(kena)} {kata}.</p>
      </div>
    </FormModal>
  );
}

export function UbahBin({ bin, zones, susunan, onClose, onHapus, onPindah }) {
  const awal = useAwal(susunan);
  const [d, setD] = useState(() => salin(bin.node));
  const rak = useMemo(() => pilihTingkat(zones), [zones]);
  const [asal] = useState(() => zones.flatMap((z) => z.racks.flatMap((r) => r.levels)).find((l) => l.bins.some((b) => b.id === bin.id))?.id || "");
  const [tuju, setTuju] = useState(asal);
  const simpan = async () => {
    const ok = await susunan.simpan((n) => {
      const semua = n.flatMap((z) => z.racks.flatMap((r) => r.levels)), dari = semua.find((l) => l.bins.some((b) => b.id === bin.id)), ke = semua.find((l) => l.id === tuju);
      if (!ke) return "Tingkat tujuannya sudah dihapus orang lain. Pilih yang lain.";
      const i = dari.bins.findIndex((b) => b.id === bin.id), baru = { ...dari.bins[i], code: rapikanKode(d.code), capacity_rolls: d.capacity_rolls || null, ...aturanDari(d) };
      if (dari === ke) dari.bins[i] = baru; else { dari.bins.splice(i, 1); ke.bins.push(baru); }
      return undefined;
    }, { awal, sentuh: [bin.id] });
    if (ok) { if (tuju !== asal) { const r = rak.find((x) => x.value === tuju); onPindah({ zona: r.zona, lemari: r.lemari }); } onClose(); }
  };
  const hapus = async () => {
    if (!await askConfirm({ title: `Hapus kotak ${bin.kode}?`, message: "Label kotaknya tidak berlaku lagi.", confirmLabel: "Hapus kotak", danger: true })) return;
    if (await susunan.simpan((n) => { n.forEach((z) => z.racks.forEach((r) => r.levels.forEach((l) => { l.bins = l.bins.filter((b) => b.id !== bin.id); }))); }, { awal, sentuh: [bin.id], kabar: `Kotak ${bin.kode} dihapus` })) onHapus();
  };
  return (
    <FormModal open onClose={onClose} testId="lp-ubahbin" size="sm" title={`Ubah kotak ${bin.kode}`} error={susunan.galat} busy={susunan.sibuk}
      footer={Kaki({ hapus: <TombolHapus apa="kotak" jumlah={bin.jumlah} sibuk={susunan.sibuk} onHapus={hapus} testId="lp-ubahbin-hapus" />, sebab: sebabTetap(bin.jumlah), susunan, bisa: Boolean(d.code?.trim()), onSimpan: simpan, testId: "lp-ubahbin-simpan" })}>
      <div className="space-y-3 text-fs-13">
        <div className="grid grid-cols-2 gap-3">
          <Isian label="Kode kotak" ket={d.code !== bin.kode ? "Cetak ulang labelnya sesudah disimpan." : ""}><input className="field w-full font-mono" value={d.code || ""} data-testid="lp-ubahbin-kode" onChange={(e) => setD({ ...d, code: e.target.value })} /></Isian>
          <Isian label="Batas isi"><Bulat nilai={d.capacity_rolls || ""} onUbah={(v) => setD({ ...d, capacity_rolls: v || null })} testId="lp-ubahbin-batas" satuan="roll" kosong="tanpa batas" /></Isian>
        </div>
        <Isian label="Letaknya" ket={tuju !== asal && bin.roll ? "Rollnya ikut berpindah alamat, dan alasannya ditanyakan." : ""}><KNSelect data-testid="lp-ubahbin-rak" value={tuju} onValueChange={setTuju} className="field w-full" options={rak} searchable={rak.length > 9} /></Isian>
        <div><span className="field-label">Barang yang boleh disimpan di kotak ini</span><NodeRulesEditor node={d} testId="lp-ubahbin" judul={`Kotak ${d.code}`} onChange={(v) => setD({ ...d, ...aturanDari(v) })} /></div>
      </div>
    </FormModal>
  );
}
