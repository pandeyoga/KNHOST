/**
 * CreateSpecialOrderForm — satu form pesanan khusus untuk komputer dan HP (G6-A): Barang · Warna & motif · Kebutuhan dalam satu
 * layar gulir. Isiannya tersimpan sendiri di perangkat; tahap desain, labdip, dan sample lahir saat pesanannya disetujui.
 */
import { useEffect, useRef, useState } from "react";
import { Plus, Send } from "lucide-react";
import useUomConversions from "../../hooks/useUomConversions";   // INV-UOM-02 — satuan dari master
import useDrafOtomatis, { bacaDraf, kunciDraf } from "../../hooks/useDrafOtomatis";
import useIntentKey from "../../hooks/useIntentKey";
import Button from "../../components/Button";
import FormModal from "../../components/FormModal";
import KNDatePicker from "../../components/KNDatePicker";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime, todayWib } from "../../utils/formatters";
import { withKey } from "../../utils/moneyRequest";
import TokoPicker from "../crm/picker/TokoPicker";
import PilihAlamatKirim from "../crm/alamat/PilihAlamatKirim";
import { useEntityScope } from "../../context/EntityScopeContext";
import useSyaratPesanan from "../../hooks/useSyaratPesanan";
import { PajakPesanan, TerminPesanan } from "../pos/SyaratPesanan";
import { BarangEditor, blankItem, Isian, itemProblems, susunBarang, WarnaMotifEditor } from "./SpecialOrderItemsEditor";
import { lepasWarnaMilikLain } from "./WarnaDiminta";

const MOTIF_SIAP = ["approved", "final_submitted", "active"];
const kosong = () => ({ pelanggan: null, items: [blankItem()], dibutuhkan: "", alamat: "", arahan: "", catatan: "" });
const tanpaKunci = (items) => items.map(({ key, warna, ...it }) => ({ ...it, warna: warna.map(({ k, ...w }) => w) }));
const terisi = (f) => Boolean(f.pelanggan || f.dibutuhkan || f.arahan || f.catatan)
  || JSON.stringify(tanpaKunci(f.items)) !== JSON.stringify(tanpaKunci([blankItem()]));

/** Isian form → badan `POST /special-orders`. Judul = nama barangnya, tidak ditanyakan dua kali. `arahan` tercetak di surat ke
 *  pemasok; `notes` hanya untuk orang dalam. */
export function susunPesanan(f, ajukan, templates = []) {
  const items = f.items.map((it) => susunBarang(it, templates));
  const lain = items.length - 1;
  return {
    customer_id: f.pelanggan?.id || "", title: `${items[0].description}${lain ? ` dan ${lain} barang lain` : ""}`, items,
    detail_level: items.every((i) => i.source_template_id || (i.fabric_type && i.gramasi)) ? "full" : "reference",
    expected_delivery: f.dibutuhkan, shipping_address_id: f.alamat, arahan: f.arahan.trim(), notes: f.catatan.trim(), submit_for_approval: ajukan,
  };
}

export default function CreateSpecialOrderForm({ onCreated, onCancel }) {
  const { unitOptions, dimensionOf } = useUomConversions();
  const { selectedEntity } = useEntityScope() || {};   // PT pesanan (KP-5): pemilih toko mengikutinya
  const [kunci] = useState(() => kunciDraf("pesanan-khusus", selectedEntity));
  const [draf, setDraf] = useState(() => bacaDraf(kunci));
  const [f, setF] = useState(() => (draf ? { ...kosong(), ...draf.isi } : kosong()));
  const [foto, setFoto] = useState({});   // kunci barang → berkas; diunggah sesudah pesanannya tersimpan
  const [templates, setTemplates] = useState([]);
  const [artworks, setArtworks] = useState([]);
  const [catatanBuka, setCatatanBuka] = useState(Boolean(f.catatan));
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("pesanan-khusus");
  const isi = (k, v) => setF((p) => ({ ...p, [k]: v }));
  const syarat = useSyaratPesanan({ customerId: f.pelanggan?.id || "", entityId: selectedEntity, khusus: true });   // PP-10
  const { selesai } = useDrafOtomatis(kunci, f, { berisi: terisi(f) });
  const hidup = useRef(true);
  useEffect(() => { hidup.current = true; return () => { hidup.current = false; }; }, []);

  useEffect(() => {
    // M10 — kain dasar pesanan khusus hanya tahap KAIN JADI (greige & benang tidak ditawarkan); tanpa tahap = kain jadi.
    axios.get(`${API}/product-templates`, { params: { ringkas: true } }).then((r) => {
      const jadi = (Array.isArray(r.data) ? r.data : r.data?.items || []).filter((t) => !t.stage || t.stage === "finished");
      setTemplates(jadi);
      // Draf lama bisa menyebut kain yang sudah tidak ada.
      if (jadi.length) setF((p) => ({ ...p, items: p.items.map((it) => (it.source_template_id && !jadi.some((t) => t.id === it.source_template_id) ? { ...it, source_template_id: "" } : it)) }));
    }).catch(() => {});
    axios.get(`${API}/design-gallery`, { params: { on_hold: "no" } })
      .then((r) => setArtworks((Array.isArray(r.data) ? r.data : []).filter((d) => MOTIF_SIAP.includes(d.status) && !d.on_hold))).catch(() => {});
  }, []);

  // M11 — satuan hanya yang relevan: sedimensi dengan satuan dasar kain; tanpa kain = satuan panjang + kg.
  const satuanUntuk = (it) => {
    const dasar = templates.find((t) => t.id === it.source_template_id)?.base_unit;
    const dim = dasar ? dimensionOf(dasar) : "";
    return dim ? unitOptions(dim) : [...unitOptions("length"), ...unitOptions("weight").filter((u) => u.value === "kg")];
  };
  const motifPelanggan = artworks.filter((d) => d.ownership !== "customer" || d.owner_customer_id === f.pelanggan?.id);
  const pilihPelanggan = (row) => setF((p) => ({ ...p, pelanggan: row, alamat: "",
    // motif dan warna milik pelanggan sebelumnya tidak boleh terbawa
    items: p.items.map((it) => ({ ...it, warna: lepasWarnaMilikLain(it.warna, row?.id || "") })).map((it) => (artworks.some((d) => d.id === it.source_design_id && d.ownership === "customer" && d.owner_customer_id !== row?.id) ? { ...it, source_design_id: "" } : it)) }));

  const kurang = [...(f.pelanggan ? [] : ["pelanggan"]), ...f.items.flatMap((it, i) => itemProblems(it, i, (foto[it.key] || []).filter((x) => x.type?.startsWith("image/")).length)),
    ...(f.dibutuhkan ? [] : ["tanggal dibutuhkan"])];
  const banyakFoto = Object.values(foto).reduce((n, x) => n + x.length, 0);

  const simpan = async (ajukan) => {
    if (syarat.kurang) { setErr(`${syarat.kurang}.`); return; }
    setBusy(true); setErr("");
    const badan = { ...susunPesanan(f, ajukan, templates), ...syarat.kirim() };
    let pesanan;
    try {
      pesanan = (await intent.send(badan, (k) => axios.post(`${API}/special-orders`, badan, withKey({}, k)))).data;
    } catch (e) {
      if (e?.response?.data?.detail?.code === "SYARAT_BERUBAH") syarat.muatUlang();   // termin dan PPN yang baru tampil di formulir ini
      setErr(apiErrorText(e)); setBusy(false); return;
    }
    selesai();
    const gagal = [];
    for (const [i, it] of f.items.entries()) {
      for (const berkas of foto[it.key] || []) {
        const fd = new FormData();
        fd.append("file", berkas, berkas.name || `foto-${Date.now()}.jpg`);
        fd.append("item_id", pesanan.items?.[i]?.id || "");
        try { await axios.post(`${API}/special-orders/${pesanan.id}/references`, fd); } catch { gagal.push(berkas.name || "foto"); }
      }
    }
    if (hidup.current) setBusy(false);
    onCreated(pesanan, gagal.length ? `${gagal.length} foto belum terunggah (${gagal.join(", ")}). Unggah lagi di rincian pesanannya.` : "");
  };
  const mulaiBaru = () => { setF(kosong()); setFoto({}); setDraf(null); setCatatanBuka(false); };

  return (
    <FormModal open onClose={onCancel} testId="special-order-form" title="Pesanan khusus baru" error={err} busy={busy} dirty={banyakFoto > 0}
      footer={<div className="kn-modal-actions">
        <Button onClick={() => simpan(false)} disabled={busy || kurang.length > 0} testId="special-order-save-draft">Simpan draf</Button>
        <Button jenis="utama" icon={Send} onClick={() => simpan(true)} sibuk={busy} disabled={kurang.length > 0} testId="special-order-save">Ajukan pesanan</Button>
      </div>}>
      <div className="grid gap-5">
        {draf && (
          <p className="flex flex-wrap items-center gap-x-2 text-fs-12 text-kn-text-2" data-testid="od-draft-notice">
            Melanjutkan isian {formatDateTime(draf.at)}. <Button jenis="teks" kecil onClick={mulaiBaru} testId="od-draft-reset">Mulai baru</Button>
          </p>
        )}
        <Isian kelompok label="Pelanggan *">
          <TokoPicker testId="od-customer" entityId={selectedEntity} value={f.pelanggan} onPick={pilihPelanggan} onClear={() => pilihPelanggan(null)} />
        </Isian>
        <Bagian judul="Barang">
          <BarangEditor items={f.items} onChange={(v) => isi("items", v)} templates={templates} unitOptionsFor={satuanUntuk} />
        </Bagian>
        <Bagian judul="Warna & motif">
          <WarnaMotifEditor customerId={f.pelanggan?.id || ""} items={f.items} onChange={(v) => isi("items", v)} artworks={motifPelanggan} foto={foto}
            onFoto={(k, berkas) => setFoto((p) => ({ ...p, [k]: berkas }))} />
        </Bagian>
        <Bagian judul="Kebutuhan">
          <div className="grid gap-3 sm:grid-cols-2">
            <Isian kelompok label="Tanggal dibutuhkan *"><KNDatePicker data-testid="od-delivery" min={todayWib()} value={f.dibutuhkan} onChange={(v) => isi("dibutuhkan", v)} /></Isian>
            {f.pelanggan && (
              <Isian kelompok label="Alamat kirim (boleh nanti)">
                <PilihAlamatKirim bolehNanti customer={f.pelanggan} value={f.alamat} onChange={(v) => isi("alamat", v)} onCustomer={(c) => isi("pelanggan", c)} testId="od-address" />
              </Isian>
            )}
            {f.pelanggan && <TerminPesanan s={syarat} testId="od-termin" />}
            {f.pelanggan && <div className="sm:col-span-2 empty:hidden"><PajakPesanan s={syarat} testId="od-ppn" /></div>}
            <Isian label="Arahan untuk pembuat" className="sm:col-span-2">
              <textarea className="textarea" rows={3} data-testid="od-arahan" value={f.arahan} onChange={(e) => isi("arahan", e.target.value)}
                placeholder="mis. warna sedikit lebih tua dari contohnya. Ikut tercetak di surat ke pemasok." />
            </Isian>
            {catatanBuka ? (
              <Isian label="Catatan internal" className="sm:col-span-2">
                <textarea className="textarea" rows={2} data-testid="od-notes" value={f.catatan} onChange={(e) => isi("catatan", e.target.value)}
                  placeholder="Hanya dibaca orang dalam, tidak pernah tercetak" />
              </Isian>
            ) : <Button jenis="teks" kecil icon={Plus} className="w-fit" onClick={() => setCatatanBuka(true)} testId="od-notes-open">Tambah catatan internal</Button>}
          </div>
        </Bagian>
        {kurang.length > 0 && terisi(f) && <p className="text-fs-12 text-kn-text-2" data-testid="od-problems">Belum diisi: {kurang.join(", ")}.</p>}
      </div>
    </FormModal>
  );
}

function Bagian({ judul, children }) {
  return (
    <section className="border-t border-kn-divider pt-4">
      <h4 className="mb-3 text-fs-14 font-semibold text-kn-text">{judul}</h4>
      {children}
    </section>
  );
}
