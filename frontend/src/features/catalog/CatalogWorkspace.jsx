/**
 * Produk & Varian: daftar artikel (`ArtikelDaftar`), rincian artikel (`ArtikelRincian`), dan alat data master (`MasterDataTools`) dalam satu
 * layar. Berkas ini memegang data dan jendela isiannya; rupanya ada di berkas-berkas itu.
 *
 * Susunannya mengikuti contoh yang disetujui pemilik 28 Des 2026 (T-11 sampai T-15, U12; kartu `docs/kartu/PRODUK-1.md`). Yang tetap dari
 * sebelumnya: alat admin data master tidak dipajang di layar kerja, hanya untuk pemegang izinnya; layar lain membuka artikel lewat
 * `kn-open-catalog` (`focus`), dan `focus.ubah` langsung membuka formulir variannya.
 */
import { cloneElement, isValidElement, useCallback, useEffect, useRef, useState } from "react";
import ErrorNotice from "../../components/ErrorNotice";
import OkNotice from "../../components/OkNotice";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { askConfirm } from "../../services/confirmService";
import { openConfig } from "../settings/config/configDeepLink";
import ArtikelDaftar, { PER_HALAMAN_ARTIKEL } from "./ArtikelDaftar";
import ArtikelRincian from "./ArtikelRincian";
import { emptyCatalogFilters } from "./CatalogFilters";
import { catalogApi, catalogChanged, catalogError } from "./catalogApi";
import { FamilyForm } from "./FamilyForm";
import { GenerateVariants } from "./GenerateVariants";
import { LinkExistingVariant } from "./LinkExistingVariant";
import MasterDataTools, { availableTools } from "./MasterDataTools";   // M20 — alat admin data master (bukan layar kerja)
import { VariantEditor } from "./VariantEditor";

const isi = (filters) => Object.fromEntries(Object.entries(filters).filter(([, v]) => v));

export default function CatalogWorkspace({ currentUser, selectedEntity, focus, legacyView }) {
  const [meta, setMeta] = useState(null); const [items, setItems] = useState([]); const [total, setTotal] = useState(0);
  const [query, setQuery] = useState(""); const [page, setPage] = useState(0); const [loading, setLoading] = useState(true); const [filters, setFilters] = useState(emptyCatalogFilters);
  const [family, setFamily] = useState(null); const [selectedId, setSelectedId] = useState(""); const [summary, setSummary] = useState(null); const [tab, setTab] = useState("variants");
  const [error, setError] = useState(""); const [notice, setNotice] = useState(""); const [tool, setTool] = useState("");
  const [modal, setModal] = useState(null);   // { jenis, bagian? }: "buat" | "ubah" | "tambah" | "satu" | "tautkan" | "varian"
  const [suppliers, setSuppliers] = useState([]);
  const lihatPemasok = can(currentUser?.permissions, "supplier", "view");   // G2-B — tanpa izinnya daftar pemasok tidak diminta (dulu 403)
  useEffect(() => { if (lihatPemasok) axios.get(`${API}/suppliers`).then(r => setSuppliers(Array.isArray(r.data) ? r.data : r.data?.items || [])).catch(() => setSuppliers([])); }, [lihatPemasok]);
  // PR-T7 (#9) — hapus permanen master = `product.view` + `product.retire` (DELETE /master/{kind}/{id}/purge → may_retire).
  const canPurge = can(currentUser?.permissions, "product", "view") && can(currentUser?.permissions, "product", "retire");
  const caps = meta?.permissions || {};
  const canExport = can(currentUser?.permissions, "product", "export");
  const toolAccess = { canUpdate: !!caps.update, canExport, hasLegacy: !!legacyView };
  const tools = availableTools(toolAccess);

  const minta = useRef(0), buka = useRef(0), letak = useRef(0);
  const load = useCallback(async () => {
    const n = ++minta.current;   // hanya jawaban permintaan terakhir yang dipakai: mengetik cepat tidak menampilkan hasil kata sebelumnya
    setLoading(true); setError("");
    try {
      const [m, d] = await Promise.all([catalogApi.meta(), catalogApi.list({ search: query, offset: page * PER_HALAMAN_ARTIKEL, limit: PER_HALAMAN_ARTIKEL, paginate: true, stok: true, ...isi(filters) })]);
      if (n !== minta.current) return;
      setMeta(m); setItems(d.items); setTotal(d.total);
    } catch (e) { if (n === minta.current) setError(catalogError(e)); } finally { if (n === minta.current) setLoading(false); }
  }, [query, page, selectedEntity, filters]);
  useEffect(() => { const t = setTimeout(load, 200); return () => clearTimeout(t); }, [load]);

  /** Buka satu artikel. `segar` = muat ulang yang sedang terbuka: yang tampil tidak dikosongkan dulu. */
  const open = useCallback(async (id, pid = "", segar = false) => {
    const n = ++buka.current;
    setTool(""); setError(""); if (!segar) { setSummary(null); setNotice(""); }
    try {
      const d = await catalogApi.detail(id);
      if (n !== buka.current) return;
      setFamily(d); setSelectedId(pid);
      const s = await catalogApi.summary(id);
      if (n === buka.current) setSummary(s);
    } catch (e) { if (n === buka.current) setError(catalogError(e)); }
  }, []);
  const tutup = useCallback(() => {
    buka.current += 1; setFamily(null); setSelectedId(""); setSummary(null); setNotice(""); setError("");
    requestAnimationFrame(() => window.scrollTo?.(0, letak.current));   // kembali ke baris yang tadi dibuka
  }, []);
  useEffect(() => { buka.current += 1; setFamily(null); setSelectedId(""); setSummary(null); }, [selectedEntity]);
  useEffect(() => {
    if (!focus?.templateId) return;
    setTab("variants");
    open(focus.templateId, focus.productId).then(() => focus.ubah && setModal({ jenis: "varian", bagian: "hpp" }));
  }, [focus, open]);
  const refresh = async (pid = selectedId) => { catalogChanged(); await Promise.all([load(), family ? open(family.id, pid, true) : null]); };
  const selesai = async (pesan, pid) => { setModal(null); setNotice(pesan); await refresh(pid); };

  const arsipkan = async () => {
    if (!await askConfirm({ title: "Arsipkan artikel ini?", message: family.name, confirmLabel: "Arsipkan", danger: true })) return;
    try { await catalogApi.archive(family.id); const nama = family.name; tutup(); setNotice(`${nama} diarsipkan.`); catalogChanged(); load(); } catch (e) { setError(catalogError(e)); }
  };
  const aksi = (k, bagian, pid) => {
    if (pid) setSelectedId(pid);
    if (k === "arsip") arsipkan();
    else if (k === "kebijakan") openConfig({ group: "rnd", key: "rnd.new_product_default_lifecycle" });
    else if (k === "ubah-varian") setModal({ jenis: "varian", bagian });
    else setModal({ jenis: k === "tambah" && !family.axes?.length ? "satu" : k, bagian });
  };

  // KODE (22 Des) — "Data SKU & impor" tidak membuat produk sendiri: tombolnya membuka formulir Induk Artikel di sini.
  const legacy = isValidElement(legacyView) ? cloneElement(legacyView, { onCreateFamily: () => { setTool(""); setModal({ jenis: "buat" }); } }) : legacyView;
  if (tool && tools.some(t => t.key === tool)) return <MasterDataTools tool={tool} access={toolAccess} legacyView={legacy} onTool={setTool} onBack={() => { setTool(""); load(); }}
    onOpenFamily={(id, nextTab) => { setTab(nextTab || "info"); open(id); }} />;   // G2-E — "Data rantai artikel" → rincian artikel

  const selected = family?.variants.find(v => v.id === selectedId) || family?.variants[0];
  const jenis = modal?.jenis;
  return <div className="grid grid-cols-[minmax(0,1fr)] gap-3 [&>.notice-bar]:!mb-0" data-testid="catalog-workspace">
    <ErrorNotice message={error} onRetry={() => (family ? refresh() : load())} testId="catalog-error" />
    <OkNotice message={notice} onDismiss={() => setNotice("")} testId="catalog-notice" />
    {!family
      ? <ArtikelDaftar daftar={{ items, total, query, setQuery, page, setPage, loading, error, load, filters, setFilters }} caps={caps} canExport={canExport} tools={tools} suppliers={lihatPemasok ? suppliers : null}
          currentUser={currentUser} onAlat={setTool} onBuat={() => setModal({ jenis: "buat" })}
          onBuka={t => { letak.current = window.scrollY || 0; setTab("variants"); open(t.id).then(() => window.scrollTo?.(0, 0)); }} />
      : <ArtikelRincian family={family} summary={summary} meta={meta} currentUser={currentUser} selectedEntity={selectedEntity} tab={tab} onTab={setTab} selectedId={selectedId} onPilih={setSelectedId}
          canPurge={canPurge} onBack={tutup} onAksi={aksi} onChanged={() => refresh()} tuju={focus} />}
    {["buat", "ubah"].includes(jenis) && <FamilyForm template={jenis === "ubah" ? family : null} bagian={modal.bagian} axisConfig={meta?.variant_axes} currentUser={currentUser} onClose={() => setModal(null)}
      onSaved={async id => { setModal(null); catalogChanged(); if (jenis === "buat") setTab("variants"); await Promise.all([load(), open(id, jenis === "ubah" ? selectedId : "", jenis === "ubah")]); setNotice(jenis === "buat" ? "Artikel tersimpan. Tambahkan warnanya sebagai varian." : "Perubahan artikel tersimpan."); }} />}
    {jenis === "tambah" && family && <GenerateVariants template={family} bolehWarna={!!caps.update} onClose={() => setModal(null)}
      onDone={r => selesai(`${r.created} varian dibuat${r.skipped ? `, ${r.skipped} kombinasi sudah ada` : ""}.`, r.variants?.[0]?.id)} />}
    {jenis === "tautkan" && family && <LinkExistingVariant template={family} onClose={() => setModal(null)} onSaved={pid => selesai("SKU tertaut. Kode dan dokumennya tetap.", pid)} />}
    {["varian", "satu"].includes(jenis) && family && <VariantEditor permissions={currentUser?.permissions} bolehSorot={can(currentUser?.permissions, "etalase", "update")} template={family} product={jenis === "varian" ? selected : null} bagian={modal.bagian} onClose={() => setModal(null)}
      onSaved={pid => selesai("Varian tersimpan.", pid || selectedId)} />}
  </div>;
}
