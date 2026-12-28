/**
 * Mengubah susunan gudang lewat jendela (T-40): tambah rak sekaligus dengan tingkat dan kotaknya, ubah zona, rak, atau satu kotak. Layar sehari-hari tetap
 * untuk dilihat. Menyimpan lewat satu pintu (`useSusunan`); kotak yang berisi atau dipakai tugas ditolak dihapus oleh server.
 */
import { useMemo, useState } from "react";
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
import { awalanKode, bagian, buatLemari, kodeBerikut, kodeBin, namaBerikut } from "./susunan";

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

export function TambahLemari({ zones, zonaAwal, susunan, onClose, onJadi }) {
  const [zona, setZona] = useState(zonaAwal || zones[0]?.id || ZONA_BARU);
  const contoh = zones.find((z) => z.id === zona)?.racks.slice(-1)[0];
  const usul = (z) => {   // mengikuti lemari terakhir di zona itu
    const c = zones.find((x) => x.id === z)?.racks.slice(-1)[0];
    const nama = c ? namaBerikut(c.name) : "Rak A1";
    return { nama, awalan: awalanKode(nama), rak: c?.levels.length || 4, bin: Math.max(1, ...(c?.levels || []).map((l) => l.bins.length), c ? 0 : 5), batas: c?.levels[0]?.bins[0]?.capacity_rolls || "" };
  };
  const [f, setF] = useState(() => ({ ...usul(zona), banyak: 1, namaZona: `Zona ${String.fromCharCode(65 + zones.length)}` }));
  const set = (k) => (v) => setF((s) => ({ ...s, [k]: v, ...(k === "nama" && s.awalan === awalanKode(s.nama) ? { awalan: awalanKode(v) } : {}) }));
  const jumlah = bulat(f.banyak, 200) * bulat(f.rak, 50) * bulat(f.bin, 200);
  const baru = useMemo(() => (jumlah > 0 && jumlah <= BATAS_BIN && f.nama.trim() && f.awalan
    ? buatLemari({ nama: f.nama.trim(), awalan: f.awalan, banyak: bulat(f.banyak, 200), rak: bulat(f.rak, 50), bin: bulat(f.bin, 200), batas: bulat(f.batas) || null }) : []), [f, jumlah]);
  const kode = kodeBin(baru);
  const ada = useMemo(() => new Set(zones.flatMap((z) => kodeBin(z.racks)).map((k) => k.toLowerCase())), [zones]);
  const kembar = kode.filter((k) => ada.has(k.toLowerCase()));
  const simpan = async () => {
    const idZona = zona === ZONA_BARU ? uid("zone") : zona;
    const ok = await susunan.simpan((n) => {
      if (zona === ZONA_BARU) n.push({ id: idZona, name: f.namaZona.trim(), function: "", rules: {}, racks: baru });
      else {
        const z = bagian(n, idZona);
        if (!z) return "Zona ini sudah dihapus orang lain. Pilih zona lain.";
        z.racks.push(...baru);
      }
      return undefined;
    }, { kabar: `${formatQty(baru.length)} rak, ${formatQty(kode.length)} kotak ditambahkan` });
    if (ok) onJadi({ zona: idZona, ...(baru.length === 1 ? { lemari: baru[0].id } : {}) });
  };
  return (
    <FormModal open onClose={onClose} testId="lp-tambah" size="md" title="Tambah rak" subtitle="Rak, tingkat, dan kotaknya dibuat sekaligus. Kode kotaknya terisi sendiri dan bisa diubah nanti."
      onSubmit={simpan} submitLabel={kode.length ? `Buat ${formatQty(kode.length)} kotak` : "Buat"} busy={susunan.sibuk} error={susunan.galat}
      submitDisabled={!kode.length || kembar.length > 0 || (zona === ZONA_BARU && !f.namaZona.trim())}>
      <div className="grid gap-3 text-fs-13 sm:grid-cols-6">
        <div className="sm:col-span-3"><Isian label="Zona">
          <KNSelect data-testid="lp-tambah-zona" value={zona} onValueChange={(v) => { setZona(v); setF((s) => ({ ...s, ...usul(v) })); }} className="field w-full"
            options={[...zones.map((z) => ({ value: z.id, label: z.name })), { value: ZONA_BARU, label: "Zona baru" }]} />
        </Isian></div>
        {zona === ZONA_BARU && <div className="sm:col-span-3"><Isian label="Nama zona baru"><input className="field w-full" value={f.namaZona} data-testid="lp-tambah-nama-zona" onChange={(e) => set("namaZona")(e.target.value)} /></Isian></div>}
        <div className="sm:col-span-3"><Isian label="Nama rak" ket={contoh ? `Mengikuti ${contoh.name}` : ""}><input className="field w-full" value={f.nama} data-testid="lp-tambah-nama" onChange={(e) => set("nama")(e.target.value)} /></Isian></div>
        <div className="sm:col-span-3"><Isian label="Awalan kode kotak"><input className="field w-full font-mono" value={f.awalan} data-testid="lp-tambah-awalan" onChange={(e) => set("awalan")(awalanKode(e.target.value))} /></Isian></div>
        <div className="sm:col-span-3"><Isian label="Berapa rak" ket={bulat(f.banyak) > 1 && baru.length ? `${baru[0].name} sampai ${baru[baru.length - 1].name}` : ""}><Bulat nilai={f.banyak} onUbah={set("banyak")} testId="lp-tambah-banyak" satuan="rak" /></Isian></div>
        <div className="sm:col-span-2"><Isian label="Tingkat per rak"><Bulat nilai={f.rak} onUbah={set("rak")} testId="lp-tambah-rak" satuan="tingkat" /></Isian></div>
        <div className="sm:col-span-2"><Isian label="Kotak per tingkat"><Bulat nilai={f.bin} onUbah={set("bin")} testId="lp-tambah-bin" satuan="kotak" /></Isian></div>
        <div className="sm:col-span-2"><Isian label="Batas isi tiap kotak"><Bulat nilai={f.batas} onUbah={set("batas")} testId="lp-tambah-batas" satuan="roll" kosong="tanpa batas" /></Isian></div>
        <p className="notice-bar !m-0 sm:col-span-6" role="status" data-testid="lp-tambah-ringkas">
          {jumlah > BATAS_BIN ? `${formatQty(jumlah)} kotak terlalu banyak untuk sekali buat. Paling banyak ${formatQty(BATAS_BIN)}.`
            : kembar.length ? `Kode ${kembar.slice(0, 3).join(", ")} sudah dipakai di gudang ini. Ganti awalan kodenya.`
              : kode.length ? <span>{formatQty(kode.length)} kotak baru: <b className="font-mono">{kode[0]}</b>{kode.length > 1 && <> sampai <b className="font-mono">{kode[kode.length - 1]}</b></>}</span>
                : "Isi nama rak, jumlah tingkat, dan jumlah kotaknya."}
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

export function UbahZona({ zona, susunan, onClose, onHapus }) {
  const [d, setD] = useState(() => salin(zona.node));
  const simpan = async () => {
    if (await susunan.simpan((n) => { Object.assign(bagian(n, zona.id), { name: d.name.trim(), ...aturanDari(d, true) }); }, { sentuh: [zona.id] })) onClose();
  };
  const hapus = async () => {
    if (!await askConfirm({ title: `Hapus ${zona.nama}?`, message: `${formatQty(zona.lemari.length)} rak dan ${formatQty(zona.jumlah.bin)} kotak di dalamnya ikut dihapus.`, confirmLabel: "Hapus zona", danger: true })) return;
    if (await susunan.simpan((n) => { n.splice(n.findIndex((z) => z.id === zona.id), 1); }, { sentuh: [zona.id], kabar: `${zona.nama} dihapus` })) onHapus();
  };
  return (
    <FormModal open onClose={onClose} testId="lp-zona" size="sm" title={`Ubah ${zona.nama}`} error={susunan.galat} busy={susunan.sibuk}
      footer={Kaki({ hapus: <TombolHapus apa="zona" jumlah={zona.jumlah} sibuk={susunan.sibuk} onHapus={hapus} testId="lp-zona-hapus" />, sebab: sebabTetap(zona.jumlah), susunan, bisa: Boolean(d.name?.trim()), onSimpan: simpan, testId: "lp-zona-simpan" })}>
      <div className="space-y-3 text-fs-13">
        <Isian label="Nama zona"><input className="field w-full" value={d.name || ""} data-testid="lp-zona-nama" onChange={(e) => setD({ ...d, name: e.target.value })} /></Isian>
        <div><span className="field-label">Barang yang boleh disimpan di zona ini</span><NodeRulesEditor node={d} kind="zone" testId="lp-zona" judul={d.name} onChange={(v) => setD({ ...d, ...aturanDari(v, true) })} />
          <span className="mt-1 block text-fs-12 text-kn-text-2">Berlaku untuk semua rak di zona ini.</span></div>
      </div>
    </FormModal>
  );
}

export function UbahLemari({ lemari, zones, susunan, onClose, onHapus, onPindah }) {
  const [d, setD] = useState(() => salin(lemari.node));
  const [zona, setZona] = useState(lemari.zona);
  const [batas, setBatas] = useState("");
  const isi = useMemo(() => Object.fromEntries(lemari.rak.flatMap((l) => l.bins.map((b) => [b.id, b.roll]))), [lemari]);
  const ubah = (fn) => setD((s) => { const n = salin(s); fn(n); return n; });
  const semua = d.levels.flatMap((l) => l.bins);
  const kosong = semua.some((b) => !(b.code || "").trim());
  const simpan = async () => {
    const ok = await susunan.simpan((n) => {
      const asal = n.find((z) => z.racks.some((r) => r.id === lemari.id)), i = asal.racks.findIndex((r) => r.id === lemari.id);
      const isiBaru = { ...asal.racks[i], ...d, name: d.name.trim() };
      if (zona === asal.id) asal.racks[i] = isiBaru;
      else {
        const tuju = bagian(n, zona);
        if (!tuju) return "Zona tujuannya sudah dihapus orang lain. Pilih zona lain.";
        asal.racks.splice(i, 1); tuju.racks.push(isiBaru);
      }
      return undefined;
    }, { sentuh: [lemari.id] });
    if (ok) { if (zona !== lemari.zona) onPindah(zona); onClose(); }
  };
  const hapus = async () => {
    if (!await askConfirm({ title: `Hapus ${lemari.nama}?`, message: `${formatQty(lemari.jumlah.bin)} kotak kosong di dalamnya ikut dihapus.`, confirmLabel: "Hapus rak", danger: true })) return;
    if (await susunan.simpan((n) => { const z = n.find((x) => x.racks.some((r) => r.id === lemari.id)); z.racks.splice(z.racks.findIndex((r) => r.id === lemari.id), 1); }, { sentuh: [lemari.id], kabar: `${lemari.nama} dihapus` })) onHapus();
  };
  return (
    <FormModal open onClose={onClose} testId="lp-lemari" size="lg" title={`Ubah ${lemari.nama}`} error={susunan.galat} busy={susunan.sibuk}
      footer={Kaki({ hapus: <TombolHapus apa="rak" jumlah={lemari.jumlah} sibuk={susunan.sibuk} onHapus={hapus} testId="lp-lemari-hapus" />, sebab: sebabTetap(lemari.jumlah), susunan, bisa: Boolean(d.name?.trim()) && !kosong, onSimpan: simpan, testId: "lp-lemari-simpan" })}>
      <div className="space-y-4 text-fs-13">
        <div className="grid gap-3 sm:grid-cols-3">
          <Isian label="Nama rak"><input className="field w-full" value={d.name || ""} data-testid="lp-lemari-nama" onChange={(e) => setD({ ...d, name: e.target.value })} /></Isian>
          <Isian label="Zona"><KNSelect data-testid="lp-lemari-zona" value={zona} onValueChange={setZona} className="field w-full" options={zones.map((z) => ({ value: z.id, label: z.name }))} /></Isian>
          <Isian label="Batas isi semua kotak">
            <span className="flex gap-1.5">
              <Bulat nilai={batas} onUbah={setBatas} testId="lp-lemari-batas" satuan="roll" kosong="tanpa batas" className="flex-1" />
              <Button testId="lp-lemari-batas-pasang" onClick={() => ubah((n) => n.levels.forEach((l) => l.bins.forEach((b) => { b.capacity_rolls = bulat(batas) || null; })))}>Pasang</Button>
            </span>
          </Isian>
        </div>
        <div><span className="field-label">Barang yang boleh disimpan di rak ini</span><NodeRulesEditor node={d} kind="rack" testId="lp-lemari" judul={d.name} onChange={(v) => setD({ ...d, ...aturanDari(v) })} /></div>
        {d.levels.map((l, li) => (
          <section key={l.id} className="kn-bagian" data-testid={`lp-rak-${li}`}>
            <div className="kn-bagian-kepala !flex-wrap">
              <span className="flex min-w-0 flex-1 items-center gap-2"><input className="field !w-40" aria-label="Nama tingkat" value={l.name || ""} data-testid={`lp-rak-${li}-nama`} onChange={(e) => ubah((n) => { n.levels[li].name = e.target.value; })} />
                <NodeRulesEditor node={l} kind="level" testId={`lp-rak-${li}`} judul={l.name} onChange={(v) => ubah((n) => { Object.assign(n.levels[li], aturanDari(v)); })} /></span>
              <Button kecil icon={Plus} testId={`lp-rak-${li}-bin`} onClick={() => ubah((n) => { n.levels[li].bins.push({ id: uid("bin"), code: kodeBerikut(n.levels[li].bins, `${awalanKode(d.name)}-L${li + 1}`), capacity_rolls: n.levels[li].bins.slice(-1)[0]?.capacity_rolls || null, function: "", rules: {} }); })}>Tambah kotak</Button>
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
        <Button icon={Plus} testId="lp-lemari-tambah-rak" onClick={() => ubah((n) => { n.levels.push({ id: uid("level"), name: n.levels.length ? namaBerikut(n.levels[n.levels.length - 1].name) : "Tingkat 1", function: "", rules: {}, bins: [] }); })}>Tambah tingkat</Button>
      </div>
    </FormModal>
  );
}

/** Batas isi untuk semua kotak di satu rak atau satu zona sekaligus. Bawaannya hanya kotak yang belum punya batas, supaya yang sudah diatur tidak tertimpa. */
export function IsiBatas({ tujuan, susunan, onClose }) {
  const [batas, setBatas] = useState("");
  const [timpa, setTimpa] = useState(false);
  const j = tujuan.jumlah, kena = timpa ? j.bin : j.tanpaBatas;
  const simpan = async () => {
    const ok = await susunan.simpan((n) => {
      const x = bagian(n, tujuan.id);
      if (!x) return "Bagian ini sudah dihapus orang lain. Tutup jendela ini, lalu lihat susunan terbarunya.";
      (x.racks || [x]).forEach((r) => r.levels.forEach((l) => l.bins.forEach((b) => { if (timpa || !b.capacity_rolls) b.capacity_rolls = bulat(batas); })));
      return undefined;
    }, { sentuh: [tujuan.id], kabar: `Batas isi ${formatQty(kena)} kotak tersimpan` });
    if (ok) onClose();
  };
  return (
    <FormModal open onClose={onClose} testId="lp-batas" size="sm" title={`Batas isi ${tujuan.nama}`} subtitle="Paling banyak berapa roll di satu kotak. Dengan batas ini sisa tempatnya terhitung."
      onSubmit={simpan} submitLabel="Simpan batas" submitDisabled={!(bulat(batas) > 0) || !kena} busy={susunan.sibuk} error={susunan.galat}>
      <div className="space-y-3 text-fs-13">
        <Isian label="Batas isi tiap kotak"><Bulat nilai={batas} onUbah={setBatas} testId="lp-batas-nilai" satuan="roll" /></Isian>
        {j.tanpaBatas < j.bin && <Centang label={`Ganti juga ${formatQty(j.bin - j.tanpaBatas)} kotak yang sudah punya batas`} checked={timpa} onChange={(e) => setTimpa(e.target.checked)} testId="lp-batas-timpa" />}
        <p className="text-kn-text-2" data-testid="lp-batas-ringkas">Berlaku untuk {formatQty(kena)} kotak.</p>
      </div>
    </FormModal>
  );
}

export function UbahBin({ bin, zones, susunan, onClose, onHapus, onPindah }) {
  const [d, setD] = useState(() => salin(bin.node));
  const rak = useMemo(() => pilihTingkat(zones), [zones]);
  const asal = useMemo(() => zones.flatMap((z) => z.racks.flatMap((r) => r.levels)).find((l) => l.bins.some((b) => b.id === bin.id))?.id || "", [zones, bin.id]);
  const [tuju, setTuju] = useState(asal);
  const simpan = async () => {
    const ok = await susunan.simpan((n) => {
      const semua = n.flatMap((z) => z.racks.flatMap((r) => r.levels)), dari = semua.find((l) => l.bins.some((b) => b.id === bin.id)), ke = semua.find((l) => l.id === tuju);
      if (!ke) return "Tingkat tujuannya sudah dihapus orang lain. Pilih yang lain.";
      const i = dari.bins.findIndex((b) => b.id === bin.id), baru = { ...dari.bins[i], code: d.code.trim(), capacity_rolls: d.capacity_rolls || null, ...aturanDari(d) };
      if (dari === ke) dari.bins[i] = baru; else { dari.bins.splice(i, 1); ke.bins.push(baru); }
      return undefined;
    }, { sentuh: [bin.id] });
    if (ok) { if (tuju !== asal) { const r = rak.find((x) => x.value === tuju); onPindah({ zona: r.zona, lemari: r.lemari }); } onClose(); }
  };
  const hapus = async () => {
    if (!await askConfirm({ title: `Hapus kotak ${bin.kode}?`, message: "Label kotaknya tidak berlaku lagi.", confirmLabel: "Hapus kotak", danger: true })) return;
    if (await susunan.simpan((n) => { n.forEach((z) => z.racks.forEach((r) => r.levels.forEach((l) => { l.bins = l.bins.filter((b) => b.id !== bin.id); }))); }, { sentuh: [bin.id], kabar: `Kotak ${bin.kode} dihapus` })) onHapus();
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
