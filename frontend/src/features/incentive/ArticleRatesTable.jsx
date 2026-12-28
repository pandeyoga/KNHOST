/**
 * ArticleRatesTable — KA-9 · bagian **2. Tarif komisi** tab Skema & Tarif: pohon tiga tingkat Kategori → Artikel →
 * Varian (pemilik 23 Nov: "user baru bisa memutuskan category dulu saja"; rancangan komisi per artikel §6.2, §6.6).
 *
 * Tingkat atas = kategori (`GET /api/incentive-rates/categories`): tarif kategori + "n artikel bertarif sendiri"; kategori
 * tanpa tarif ditulis "Belum ada tarif — sales tidak mendapat komisi untuk kategori ini" + "Atur tarif kategori". Buka
 * kategori → artikelnya (`GET …/articles?category=`, 50 per muat): tarif sendiri atau "ikut kategori Rp …". Buka artikel →
 * varian (`GET …/articles/{id}/variants`): "ikut artikel" / "ikut kategori" / tarif sendiri. Tarif yang tampil dipilih
 * server dengan fungsi mesin komisi (`commission_rules.pilih_tarif`), jadi layar = angka yang dipakai mesin.
 *
 * Bilah daftar: cari artikel lintas kategori · Kategori ▾ · jumlah · [Ubah banyak (n)] [Unduh Excel] [Unggah Excel]. Ubah
 * satu tarif = pop-up `RateFormModal` (R15: "Berlaku untuk" PT ini / Semua PT; tarif Semua PT diubah di tempat); "Hapus
 * tarif" milik PT ini (artikel/varian: kembali ikut tingkat di atasnya) beralasan — tarif Semua PT dihapus dari mode
 * "Semua PT" (`GroupRatesList`); Riwayat per tarif = Jejak Audit (`audit.view`). Tombol menurut izin: ubah `sales_force.update`, hapus `sales_force.delete`
 * (`canCurrent`, sama dengan izin endpoint). Unggah Excel = `RatesExcelImport`.
 * Tinjauan akhir M6 — konfirmasi "Hapus tarif" menyebut tarif pengganti yang sebenarnya (`fallback` dari server: tarif yang
 * berlaku bila tarif PT ini di tingkat itu dihapus — tarif Semua PT di tingkat yang sama, atau tingkat di atasnya).
 */
import { Fragment, useCallback, useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronRight, Download, History, Layers, Trash2, Upload } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import AuditHistoryPanel from "../../components/AuditHistoryPanel";
import ErrorNotice from "../../components/ErrorNotice";
import FormModal from "../../components/FormModal";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import FilterSelect from "../../components/FilterSelect";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import RowMenu from "../../components/RowMenu";
import { ListToolbar, SearchInput } from "../../components/ListPageParts";
import { askReason } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatCurrency, todayWib } from "../../utils/formatters";
import { canCurrent } from "../../config/roles";
import RateFormModal, { BulkRateModal } from "./RateFormModal";
import RatesExcelImport from "./RatesExcelImport";

export const TEKS_KATEGORI_TANPA_TARIF = "Belum ada tarif — sales tidak mendapat komisi untuk kategori ini";
export const TEKS_TANPA_UBAH = "Mengubah tarif komisi butuh akses Ubah di modul Pengawasan Tim Sales & Kredit.";
export const TEKS_MULAI = "Mulai dari tarif kategori: cukup atur tarif tiap kategori. Tarif artikel dan varian boleh "
  + "menyusul — tanpa isian, artikel ikut kategorinya dan varian ikut artikelnya.";
const UKURAN = 50;
const CARI = "__cari__";

/** Ringkasan tarif satu baris pohon: { teks, sub, sendiri (tarif PT ini di tingkat itu), adaDiTingkat (tarif di tingkat
 *  itu ada — milik PT ini atau Semua PT; R15: keduanya diubah di tempat lewat pop-up), lingkup, kosong }. */
export function ringkasTarif(tingkat, rate) {
  if (!rate) {
    return { teks: tingkat === "kategori" ? TEKS_KATEGORI_TANPA_TARIF : "Belum ada tarif — kategorinya belum bertarif",
      sub: "", sendiri: false, adaDiTingkat: false, lingkup: "", kosong: true };
  }
  const asal = tingkat === "kategori" ? "kategori" : (rate.asal_tingkat || "kategori");
  const semuaPt = rate.asal_lingkup === "semua_pt";
  const rp = formatCurrency(rate.per_unit_amount);
  const lingkup = semuaPt ? "semua_pt" : "pt";
  if (asal === tingkat) {
    return { teks: rp, sub: semuaPt ? "tarif Semua PT" : tingkat === "kategori" ? "tarif kategori" : "tarif sendiri",
      sendiri: !semuaPt, adaDiTingkat: true, lingkup, kosong: false };
  }
  return { teks: `ikut ${asal} ${rp}${semuaPt ? " (Semua PT)" : ""}`, sub: "", sendiri: false, adaDiTingkat: false, lingkup,
    kosong: false };
}

const LINGKUP_TEKS = { pt: "PT ini", semua_pt: "Semua PT" };

/** M6 — kalimat akibat menghapus tarif PT ini di satu tingkat. `fallback` (server) = tarif yang berlaku sesudahnya
 *  (`{per_unit_amount, asal_tingkat, asal_lingkup}`), `{tanpa_tarif:true}` = tanpa tarif; tanpa `fallback` = kalimat umum. */
export function akibatHapus(tingkat, fallback, kategori = "") {
  if (fallback?.tanpa_tarif) {
    return `Sesudah dihapus, ${tingkat} ini tidak punya tarif lagi — sales tidak mendapat komisi untuknya.`;
  }
  if (fallback) {
    const asal = `tarif ${fallback.asal_tingkat || "kategori"} ${LINGKUP_TEKS[fallback.asal_lingkup] || ""}`.trim();
    return `Sesudah dihapus, ${tingkat} ini memakai ${asal} ${formatCurrency(fallback.per_unit_amount)}.`;
  }
  return tingkat === "artikel" ? `Artikel ini kembali ikut tarif artikel Semua PT bila ada, atau tarif kategori ${kategori}.`
    : tingkat === "varian" ? "Varian ini kembali ikut tarif artikelnya (PT ini atau Semua PT), atau tarif kategori bila artikelnya tidak bertarif."
      : "Kategori ini memakai tarif Semua PT bila ada; bila tidak, sales tidak mendapat komisi untuk kategori ini.";
}

/** Batas margin tampil: "50 %" · 0/kosong = "tidak dibatasi". */
const teksBatas = (rate) => (!rate ? "—" : Number(rate.margin_cap_pct || 0) > 0
  ? `${String(rate.margin_cap_pct).replace(".", ",")} %` : "tidak dibatasi");

function SelTarif({ r, testId }) {
  return (
    <span data-testid={testId} className={r.kosong ? "text-kn-warning-text" : r.sub ? "font-semibold" : "text-kn-text-2"} title={r.kosong ? r.teks : undefined}>
      <span>{r.teks}</span>
      {r.sub && <span className="ml-2 text-fs-12 font-normal text-kn-text-2">{r.sub}</span>}
    </span>
  );
}

/** Sel nama bertingkat: tombol lipat (varian tanpa tombol) lalu nama dan keterangan abu dalam satu baris. */
function SelNama({ tingkat, buka, onGanti, testId, nama, ket, depan = null }) {
  const Ikon = buka ? ChevronDown : ChevronRight;
  return (
    <span className="inline-flex max-w-full items-center" style={{ paddingLeft: tingkat * 18 }}>
      {onGanti ? (
        <button type="button" className="kn-tree-toggle" aria-expanded={!!buka} data-testid={testId} aria-label={`${buka ? "Lipat" : "Buka"} ${nama}`}
          onClick={(e) => { e.stopPropagation(); onGanti(); }}><Ikon size={14} aria-hidden="true" /></button>
      ) : <span className="kn-tree-toggle" aria-hidden="true" />}
      {depan}
      <span className="min-w-0 truncate"><b>{nama}</b>{ket ? <span className="ml-2 text-fs-12 text-kn-text-2">{ket}</span> : null}</span>
    </span>
  );
}

export default function ArticleRatesTable({ entityId, pt, ptPendek, bawaanBatas, bolehSemuaPt = true, dasarHarga = "" }) {
  const canUpdate = canCurrent("sales_force", "update");
  const canDelete = canCurrent("sales_force", "delete");
  const canAudit = canCurrent("audit", "view");
  const [kat, setKat] = useState({ state: "loading", items: [], err: "" });
  const [buka, setBuka] = useState({});          // kategori → terbuka
  const [artikel, setArtikel] = useState({});    // kategori | CARI → { state, items, total, page, err }
  const [bukaArt, setBukaArt] = useState({});    // template_id → terbuka
  const [varian, setVarian] = useState({});      // template_id → { state, items, err }
  const [cari, setCari] = useState("");
  const [term, setTerm] = useState("");
  const [filterKat, setFilterKat] = useState("");
  const [pilih, setPilih] = useState({});        // template_id → nama artikel (ubah banyak)
  const [sasaran, setSasaran] = useState(null);  // pop-up tarif
  const [bulk, setBulk] = useState(false);
  const [impor, setImpor] = useState(false);
  const [riwayat, setRiwayat] = useState(null);
  const [notice, setNotice] = useState("");
  const [err, setErr] = useState("");
  const status = useRef({});
  status.current = { buka, bukaArt, artikel, term, filterKat };
  const urutan = useRef({});                     // kunci daftar → nomor muat terakhir (jawaban lama diabaikan)

  const muatKategori = useCallback(async () => {
    try {
      const r = await axios.get(`${API}/incentive-rates/categories`, { params: { entity_id: entityId } });
      setKat({ state: "ready", items: r.data?.items || [], err: "" });
    } catch (e) { setKat({ state: "error", items: [], err: apiErrorText(e) || "" }); }
  }, [entityId]);

  const muatArtikel = useCallback(async (kunci, page = 1, ukuran = UKURAN) => {
    const { term: t, filterKat: fk } = status.current;
    const params = kunci === CARI
      ? { entity_id: entityId, search: t, ...(fk ? { category: fk } : {}), page, page_size: ukuran }
      : { entity_id: entityId, category: kunci, page, page_size: ukuran };
    const no = (urutan.current[kunci] || 0) + 1;
    urutan.current[kunci] = no;
    setArtikel((a) => ({ ...a, [kunci]: { items: [], ...(a[kunci] || {}), state: "loading" } }));
    try {
      const r = await axios.get(`${API}/incentive-rates/articles`, { params });
      if (urutan.current[kunci] !== no) return;   // pencarian lebih baru sudah dikirim
      const d = r.data || {};
      setArtikel((a) => {
        const lama = page > 1 ? (a[kunci]?.items || []) : [];
        const ada = new Set(lama.map((x) => x.template_id));
        const items = [...lama, ...(d.items || []).filter((x) => !ada.has(x.template_id))];
        // R16 — `page` = jumlah halaman ber-UKURAN yang sudah termuat (muat ulang berukuran besar sesudah menyimpan
        // tetap membuat "berikutnya" meminta halaman yang benar, tanpa baris kembar).
        return { ...a, [kunci]: { state: "ready", err: "", total: d.total || 0, items,
          page: Math.max(1, Math.ceil(items.length / UKURAN)) } };
      });
    } catch (e) {
      if (urutan.current[kunci] !== no) return;
      setArtikel((a) => ({ ...a, [kunci]: { items: [], ...(a[kunci] || {}), state: "error", err: apiErrorText(e) || "" } }));
    }
  }, [entityId]);

  const muatVarian = useCallback(async (tid) => {
    setVarian((v) => ({ ...v, [tid]: { items: [], ...(v[tid] || {}), state: "loading" } }));
    try {
      const r = await axios.get(`${API}/incentive-rates/articles/${tid}/variants`, { params: { entity_id: entityId } });
      setVarian((v) => ({ ...v, [tid]: { state: "ready", items: r.data?.items || [], err: "" } }));
    } catch (e) { setVarian((v) => ({ ...v, [tid]: { items: [], state: "error", err: apiErrorText(e) || "" } })); }
  }, [entityId]);

  /** Sesudah menulis: kategori + daftar artikel yang terbuka (sebanyak yang sudah dimuat) + varian yang terbuka. Daftar
   *  yang tertutup dibuang dari simpanan (R16) supaya dibuka lagi = dimuat baru, bukan angka lama. */
  const muatUlang = useCallback(async () => {
    const s = status.current;
    const kunci = [...(s.term ? [CARI] : []), ...Object.keys(s.buka).filter((k) => s.buka[k])];
    setArtikel((a) => Object.fromEntries(Object.entries(a).filter(([k]) => kunci.includes(k))));
    setVarian((v) => Object.fromEntries(Object.entries(v).filter(([t]) => s.bukaArt[t])));
    await Promise.all([muatKategori(),
      ...kunci.map((k) => muatArtikel(k, 1, Math.min(200, Math.max(UKURAN, (s.artikel[k]?.items || []).length)))),
      ...Object.keys(s.bukaArt).filter((t) => s.bukaArt[t]).map(muatVarian)]);
  }, [muatKategori, muatArtikel, muatVarian]);

  useEffect(() => {
    setBuka({}); setBukaArt({}); setArtikel({}); setVarian({}); setPilih({});
    muatKategori();
  }, [muatKategori]);
  useEffect(() => { const t = window.setTimeout(() => setTerm(cari.trim()), 300); return () => window.clearTimeout(t); }, [cari]);
  useEffect(() => { if (term) muatArtikel(CARI); }, [term, filterKat, muatArtikel]);
  useEffect(() => {
    if (!filterKat || term) return;
    setBuka((b) => ({ ...b, [filterKat]: true }));
    if (!status.current.artikel[filterKat]) muatArtikel(filterKat);
  }, [filterKat, term, muatArtikel]);

  const togKategori = (c) => {
    setNotice("");
    const jadi = !buka[c];
    setBuka((b) => ({ ...b, [c]: jadi }));
    if (jadi && !artikel[c]) muatArtikel(c);
  };
  const togArtikel = (tid) => {
    setNotice("");
    const jadi = !bukaArt[tid];
    setBukaArt((b) => ({ ...b, [tid]: jadi }));
    if (jadi && !varian[tid]) muatVarian(tid);
  };
  const tersimpan = async (pesan) => { setSasaran(null); setNotice(pesan); setErr(""); await muatUlang(); };

  const hapus = async ({ tingkat, nama, rate, kategori, fallback }) => {
    const akibat = akibatHapus(tingkat, fallback, kategori);
    const reason = await askReason({ title: `Hapus tarif ${tingkat} ${nama}?`,
      message: `${akibat} Berlaku untuk pesanan yang dibuat sesudah dihapus.`, reasonLabel: "Alasan penghapusan",
      confirmLabel: "Hapus tarif", danger: true, testId: "rates-delete-confirm" });
    if (reason === null) return;
    setNotice("");
    try {
      await axios.delete(`${API}/incentive-rates/${rate.rate_id}`, { params: { reason } });
      setNotice(`Tarif ${tingkat} ${nama} dihapus.`); setErr("");
      await muatUlang();
    } catch (e) { setErr(apiErrorText(e) || "Tarif gagal dihapus."); }
  };

  const unduh = async () => {
    setNotice("");
    try {
      const r = await axios.get(`${API}/incentive-rates/export`, { params: { entity_id: entityId }, responseType: "blob" });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement("a");
      a.href = url; a.download = `tarif-komisi-${ptPendek || "pt"}-${todayWib()}.xlsx`;
      document.body.appendChild(a); a.click(); a.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (e) { setErr(apiErrorText(e) || "Excel tarif gagal diunduh."); }
  };

  /** Satu baris bertarif di tabel: `{ id, testId, prefix, kunci, info, rate, nama (sel), sasaranBaru, onGanti? }`. */
  const baris = (jenis, prefix, kunci, rate, isi) => {
    const info = ringkasTarif(jenis, rate);
    return { id: `${prefix}-${kunci}`, testId: `${prefix}-${kunci}`, prefix, kunci, info, rate, jenis, ...isi,
      sasaranBaru: { ...isi.sasaranBaru, tingkat: jenis, rate, sendiri: info.sendiri, adaDiTingkat: info.adaDiTingkat } };
  };
  const catatan = (id, tingkat, isi, testId) => ({ id, testId, catatan: isi, tingkat });

  const barisVarian = (a, tingkat) => {
    const v = varian[a.template_id];
    const id = `var-${a.template_id}`;
    if (!v || v.state === "loading") return [catatan(id, tingkat, <span role="status">Memuat varian…</span>)];
    if (v.state === "error") return [catatan(id, tingkat, <ErrorNotice message={`Varian tidak bisa dimuat. ${v.err}`.trim()} onRetry={() => muatVarian(a.template_id)} />)];
    if (!v.items.length) return [catatan(id, tingkat, "Artikel ini belum punya varian aktif.")];
    return v.items.map((p) => baris("varian", "rates-var", p.product_id, p.rate, {
      nama: <SelNama tingkat={tingkat} nama={p.name || p.sku} ket={p.name ? p.sku : ""} />,
      sasaranBaru: { nama: p.sku || p.name, product_id: p.product_id, fallback: p.fallback } }));
  };

  const barisArtikel = (kunci, cariMode) => {
    const d = artikel[kunci];
    const tingkat = cariMode ? 0 : 1;
    const id = `art-${kunci}`;
    if (!d || (d.state === "loading" && !d.items.length)) return [catatan(id, tingkat, <span role="status">Memuat artikel…</span>)];
    if (d.state === "error") return [catatan(id, tingkat, <ErrorNotice message={`Artikel tidak bisa dimuat. ${d.err}`.trim()} onRetry={() => muatArtikel(kunci)} />)];
    if (!d.items.length) return [catatan(id, tingkat, cariMode ? `Tidak ada artikel yang cocok dengan “${term}”.` : "Belum ada artikel aktif di kategori ini.", "rates-art-empty")];
    const hasil = d.items.flatMap((a) => {
      const ganti = () => togArtikel(a.template_id);
      return [baris("artikel", "rates-art", a.template_id, a.rate, { onGanti: ganti,
        nama: <SelNama tingkat={tingkat} buka={bukaArt[a.template_id]} onGanti={ganti} testId={`rates-art-toggle-${a.template_id}`} nama={a.name}
          ket={[a.code, cariMode && a.category, a.variant_exceptions ? `${a.variant_exceptions} varian bertarif sendiri` : ""].filter(Boolean).join(" · ")}
          depan={canUpdate ? <input type="checkbox" className="mr-2 shrink-0" aria-label={`Pilih ${a.name}`} data-testid={`rates-art-pick-${a.template_id}`}
            checked={!!pilih[a.template_id]} onClick={(e) => e.stopPropagation()} onChange={() => setPilih((s) => {
              const n = { ...s };
              if (n[a.template_id]) delete n[a.template_id]; else n[a.template_id] = a.name;
              return n;
            })} /> : null} />,
        sasaranBaru: { nama: a.name, template_id: a.template_id, kategori: a.category, fallback: a.fallback } }),
      ...(bukaArt[a.template_id] ? barisVarian(a, tingkat + 1) : [])];
    });
    if (d.items.length < d.total) {
      hasil.push(catatan(`${id}-lagi`, tingkat, (
        <button type="button" className="link-button" data-testid={`rates-more-${kunci}`} disabled={d.state === "loading"}
          onClick={() => muatArtikel(kunci, (d.page || 1) + 1)}>Tampilkan {Math.min(UKURAN, d.total - d.items.length)} artikel berikutnya ({d.items.length} dari {d.total})</button>)));
    }
    return hasil;
  };

  const barisKategori = (c) => {
    const ganti = () => togKategori(c.category);
    return [baris("kategori", "rates-cat", c.category, c.rate, { onGanti: ganti,
      nama: <SelNama tingkat={0} buka={buka[c.category]} onGanti={ganti} testId={`rates-cat-toggle-${c.category}`} nama={c.category}
        ket={`${c.articles} artikel${c.articles_own_rate ? ` · ${c.articles_own_rate} bertarif sendiri` : ""}`} />,
      sasaranBaru: { nama: c.category, category: c.category, fallback: c.fallback } }),
    ...(buka[c.category] ? barisArtikel(c.category, false) : [])];
  };

  /** Aksi satu baris: Ubah/Atur tarif, sisanya di menu. */
  const aksi = (r) => (r.catatan ? null : (
    <span className="inline-flex items-center gap-1.5">
      {canUpdate && <Button kecil testId={`${r.prefix}-edit-${r.kunci}`} onClick={() => { setNotice(""); setSasaran(r.sasaranBaru); }}>
        {r.info.adaDiTingkat ? "Ubah" : r.jenis === "kategori" ? "Atur tarif kategori" : "Atur tarif"}</Button>}
      <RowMenu label={`Aksi lain tarif ${r.sasaranBaru.nama}`} testId={`${r.prefix}-menu-${r.kunci}`} items={[
        canAudit && r.info.adaDiTingkat && { key: "riwayat", label: "Riwayat tarif", icon: History, testId: `${r.prefix}-history-${r.kunci}`,
          onClick: () => setRiwayat({ id: r.rate.rate_id, nama: r.sasaranBaru.nama }) },
        canDelete && r.info.sendiri && { key: "hapus", label: "Hapus tarif", icon: Trash2, bahaya: true, testId: `${r.prefix}-delete-${r.kunci}`,
          onClick: () => hapus(r.sasaranBaru) },
      ]} />
    </span>
  ));

  const kategori = kat.items.filter((c) => !filterKat || c.category === filterKat);
  const nPilih = Object.keys(pilih).length;
  const belumAdaTarif = kat.state === "ready" && kat.items.length > 0 && kat.items.every((c) => !c.rate);
  return (
    <div className="space-y-2" data-testid="rates-tree">
      <ListToolbar testId="rates-toolbar" count={kat.state !== "ready" ? null : term ? `${artikel[CARI]?.total ?? 0} artikel` : `${kategori.length} kategori`}
        actions={<>
          {canUpdate && nPilih > 0 && <Button jenis="teks" testId="rates-pick-clear" onClick={() => setPilih({})}>Batalkan pilihan</Button>}
          {canUpdate && <Button icon={Layers} testId="rates-bulk" disabled={!nPilih} title={nPilih ? undefined : "Centang artikel yang akan diubah."}
            onClick={() => { setNotice(""); setBulk(true); }}>{nPilih ? `Ubah banyak (${nPilih})` : "Ubah banyak"}</Button>}
          <Button icon={Download} testId="rates-download" onClick={unduh}>Unduh Excel</Button>
          {canUpdate && <Button icon={Upload} testId="rates-upload" onClick={() => { setNotice(""); setImpor(true); }}>Unggah Excel</Button>}
        </>}>
        <SearchInput value={cari} onChange={setCari} placeholder="Cari nama atau kode artikel" testId="rates-search" />
        <FilterSelect testId="rates-category-filter" ariaLabel="Kategori" value={filterKat} onChange={(v) => setFilterKat(v || "")}
          options={[{ key: "", label: "Semua kategori" }, ...kat.items.map((c) => ({ key: c.category, label: c.category }))]} />
      </ListToolbar>
      {!canUpdate && <p className="text-fs-13 text-kn-text-2" data-testid="rates-why">{TEKS_TANPA_UBAH}</p>}
      {belumAdaTarif && <p className="text-fs-13" data-testid="rates-start-hint">{TEKS_MULAI}</p>}
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId="rates-notice" />
      {err && <ErrorNotice testId="rates-error" message={err} onDismiss={() => setErr("")} />}

      {kat.state === "error" ? (
        <ErrorNotice testId="rates-load-error" message={`Tarif komisi tidak bisa dimuat. ${kat.err}`.trim()} onRetry={muatKategori} />
      ) : (
        <ResponsiveTable halaman={false} testId="rates" rows={kat.state === "ready" ? (term ? barisArtikel(CARI, true) : kategori.flatMap(barisKategori)) : []} loading={kat.state === "loading"}
          rowTestId={(r) => r.testId} onRowClick={(r) => r.onGanti?.()} what="tarif komisi" actions={canUpdate || canDelete || canAudit ? aksi : undefined}
          empty={<EmptyState compact testId="rates-none" title="Belum ada kategori dengan artikel aktif." text="Tambahkan kategori dan artikel di Master Produk." />}
          columns={[
            { key: "nama", header: term ? "Artikel" : "Kategori, artikel, varian", mobile: "title", lebar: 520,
              render: (r) => (r.catatan ? <span className="text-fs-13 text-kn-text-2" style={{ paddingLeft: r.tingkat * 18 + 28 }}>{r.catatan}</span> : r.nama) },
            { key: "tarif", header: "Tarif per satuan dasar", align: "right", mobile: "field", mobileWrap: true, priority: 0, lebar: 380,
              render: (r) => (r.catatan ? " " : <SelTarif r={r.info} testId={`${r.prefix}-rate-${r.kunci}`} />) },
            { key: "batas", header: "Batas margin", align: "right",
              render: (r) => (r.catatan ? " " : <span className={r.info.adaDiTingkat ? "" : "text-kn-text-2"}>{teksBatas(r.rate)}</span>) },
          ]} />
      )}

      <RateFormModal sasaran={sasaran} entityId={entityId} pt={pt} bawaanBatas={bawaanBatas} bolehSemuaPt={bolehSemuaPt}
        dasarHarga={dasarHarga} onClose={() => setSasaran(null)} onSaved={tersimpan} />
      {bulk && <BulkRateModal ids={Object.keys(pilih)} entityId={entityId} pt={pt} onClose={() => setBulk(false)}
        onSaved={async (r) => {
          const n = nPilih;
          setBulk(false); setPilih({});
          await tersimpan(`Tarif ${n} artikel disimpan: ${r.created || 0} baru, ${r.updated || 0} diubah.`);
        }} />}
      {impor && <RatesExcelImport entityId={entityId} pt={pt} onClose={() => setImpor(false)}
        onApplied={async (r) => { setImpor(false); await tersimpan(`Excel diterapkan: ${r.created || 0} tarif baru, ${r.updated || 0} diubah.`); }} />}
      {riwayat && (
        <FormModal open onClose={() => setRiwayat(null)} testId="rates-history" icon={History} size="lg" title={`Riwayat tarif ${riwayat.nama}`} subtitle={pt}>
          <AuditHistoryPanel entityType="incentive_rate" entityId={riwayat.id} testIdPrefix="rates-history-list" />
        </FormModal>
      )}
    </div>
  );
}
