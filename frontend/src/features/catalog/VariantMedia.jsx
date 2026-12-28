/**
 * VariantMedia — bagian Foto di rincian varian (T-14). Kosong = satu baris dengan tombol unggah, bukan kotak abu besar.
 *
 * Berkas bisa ditarik ke bagian ini. Foto produk diunggah lewat tombolnya; detail bahan, mockup, dan artwork lewat titik tiga. Foto yang
 * belum disetujui bertanda, dan hanya yang disetujui yang dilihat tim sales. Mockup AI dan pengambilan dari desain R&D memakai jendela
 * (`FormModal`), jadi isiannya dijaga dan tidak bisa terkirim dua kali.
 * `minta` berganti = kepala artikel meminta pemilih berkas dibuka ("Tambah foto").
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { ArrowLeft, ArrowRight, Check, ImageOff, Link2, RefreshCw, Star, Trash2, Upload, Wand2, X } from "lucide-react";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import HelpTip from "../../components/HelpTip";
import { Blok } from "../../components/Kotak";
import MediaLightbox from "../../components/MediaLightbox";
import OkNotice from "../../components/OkNotice";
import { mediaUrl } from "../../components/ProductGallery";
import RowMenu from "../../components/RowMenu";
import StatusBadge from "../../components/StatusBadge";
import { askConfirm } from "../../services/confirmService";
import { onImageError } from "../../utils/productImage";
import { catalogApi, catalogError } from "./catalogApi";
import { AmbilDesain, BuatMockup } from "./MediaDariLuar";
import { JEDA_PILIH } from "./useStokVarian";

const JENIS = { photo: "Foto produk", detail: "Detail bahan", mockup: "Mockup", artwork: "Artwork" };
/** Foto dari satu varian atau beberapa yang tampak kembar; tiap foto tahu miliknya siapa. null = belum ada yang termuat. */
const dari = (asal) => (asal.some((a) => a.items) ? asal.flatMap((a) => (a.items || []).map((m) => ({ ...m, pemilik: a.id }))) : null);
const TERIMA = "image/jpeg,image/png,image/webp";

/** `kembar` = varian lain yang tampak sama bagi orang ini (mutunya disembunyikan): fotonya ikut ditampilkan, sama dengan hitungan di daftarnya. */
export const VariantMedia = ({ product, kembar = [], meta, onChanged, minta = 0, className = "" }) => {
  const caps = meta?.permissions || {}, ids = [product, ...kembar].map((p) => p.id).join(",");
  const [items, setItems] = useState(() => dari([product, ...kembar].map((p) => ({ id: p.id, items: p.media }))));   // sudah ikut di rincian artikel: tampil seketika, lalu disegarkan
  const [cover, setCover] = useState(product.cover_media_id || "");
  const [error, setError] = useState(""); const [notice, setNotice] = useState(""); const [busy, setBusy] = useState(false);
  const [saring, setSaring] = useState("all"); const [jendela, setJendela] = useState(""); const [lihat, setLihat] = useState(-1); const [atas, setAtas] = useState(false);
  const fileRef = useRef(null), jenis = useRef("photo"), kotak = useRef(null), jalan = useRef(false);

  const load = useCallback(async () => {
    try {
      const semuaFoto = await Promise.all(ids.split(",").map((id) => catalogApi.media(id).then((d) => ({ id, ...d }))));
      setItems(dari(semuaFoto) || []); setCover(semuaFoto.map((d) => d.cover_media_id).find(Boolean) || ""); setError("");
    }
    catch (e) { setError(catalogError(e)); setItems((x) => x || []); }
  }, [ids]);
  useEffect(() => { const t = setTimeout(load, JEDA_PILIH); return () => clearTimeout(t); }, [load]);

  /** Satu perubahan sekaligus; ketukan kedua selama masih berjalan diabaikan. → { ok, error } */
  const act = async (fn) => {
    if (jalan.current) return { ok: false, error: "" };
    jalan.current = true; setBusy(true); setError(""); setNotice("");
    try { await fn(); await load(); onChanged?.(); return { ok: true, error: "" }; }
    catch (e) { return { ok: false, error: catalogError(e) }; }
    finally { jalan.current = false; setBusy(false); }
  };
  const ubah = async (fn) => { const r = await act(fn); if (!r.ok && r.error) setError(r.error); };
  const upload = async (files) => {
    const batch = Array.from(files || []);
    if (!batch.length || jalan.current) return;
    jalan.current = true; setBusy(true); setError(""); setNotice("");
    let n = 0; const gagal = [];
    for (const f of batch) { try { await catalogApi.upload(product.id, f, jenis.current); n += 1; } catch (e) { gagal.push(`${f.name}: ${catalogError(e)}`); } }
    await load(); if (n) onChanged?.();
    if (n) setNotice(`${n} berkas tersimpan${caps.review ? ". Setujui supaya tampil untuk sales." : ", menunggu ditinjau."}`);
    setError(gagal.join("; ")); jalan.current = false; setBusy(false);
    if (fileRef.current) fileRef.current.value = "";
  };
  const pilihBerkas = (k = "photo") => { jenis.current = k; fileRef.current?.click(); };
  useEffect(() => { if (minta && caps.update) { kotak.current?.scrollIntoView?.({ block: "nearest" }); pilihBerkas(); } }, [minta]);

  const semua = items || [], jumlah = semua.reduce((a, m) => ({ ...a, [m.kind]: (a[m.kind] || 0) + 1 }), {});
  const banyakJenis = Object.keys(jumlah).length > 1;
  const tampil = saring === "all" || !banyakJenis ? semua : semua.filter((m) => m.kind === saring);
  const patch = (m, data) => () => ubah(() => catalogApi.mediaPatch(m.pemilik, m.id, data));
  const hapus = async (m) => { if (await askConfirm({ title: "Hapus foto ini?", message: m.filename, danger: true, confirmLabel: "Hapus" })) ubah(() => catalogApi.mediaDelete(m.pemilik, m.id)); };
  const seret = caps.update ? {
    onDragOver: (e) => { e.preventDefault(); setAtas(true); }, onDragLeave: (e) => { if (!e.currentTarget.contains(e.relatedTarget)) setAtas(false); },
    onDrop: (e) => { e.preventDefault(); setAtas(false); jenis.current = "photo"; upload(e.dataTransfer?.files); },
  } : {};

  return (
    <div ref={kotak} data-testid={`variant-media-${product.id}`} className={`scroll-mb-4 ${className}`} {...seret}>
      <Blok className={`!border-t ${atas ? "bg-kn-action-soft" : ""}`}
        judul={<span className="inline-flex items-center gap-1" data-testid="media-heading">Foto <span className="font-normal text-kn-text-2">({semua.length} dari {meta?.max_media || 30})</span>
          <HelpTip testId="media-help" text="Foto utama dan urutan di sini adalah yang dilihat tim sales. Hanya foto yang disetujui yang tampil di katalog." /></span>}
        kanan={(
          <div className="flex flex-wrap items-center gap-x-1">
            {caps.update && semua.length > 0 && <Button jenis="teks" kecil icon={Upload} testId="media-upload-button" sibuk={busy} onClick={() => pilihBerkas()}>Unggah lagi</Button>}
            {caps.update && <Button jenis="teks" kecil icon={Wand2} testId="media-ai-toggle" onClick={() => setJendela("ai")}>Buat mockup (AI)</Button>}
            {caps.update && caps.rnd_view && <Button jenis="teks" kecil icon={Link2} testId="media-design-toggle" onClick={() => setJendela("desain")}>Ambil dari desain R&D</Button>}
            <RowMenu label="Pilihan foto" testId="media-lainnya" items={[
              ...(caps.update ? ["detail", "mockup", "artwork"].map((k) => ({ key: k, label: `Unggah ${JENIS[k].toLowerCase()}`, icon: Upload, testId: `media-upload-${k}`, disabled: busy, onClick: () => pilihBerkas(k) })) : []),
              { key: "ulang", label: "Muat ulang foto", icon: RefreshCw, testId: "media-refresh", onClick: load },
            ]} />
          </div>
        )}>
        {caps.update && <input data-testid="media-file-input" ref={fileRef} type="file" accept={TERIMA} multiple className="sr-only" tabIndex={-1} aria-hidden="true" disabled={busy} onChange={(e) => upload(e.target.files)} />}
        <ErrorNotice message={error} onDismiss={() => setError("")} testId="media-error" />
        <OkNotice message={notice} onDismiss={() => setNotice("")} testId="media-notice" />
        {banyakJenis && (
          <FilterSelect testId="media-kind-filter" ariaLabel="Saring jenis berkas" className="mb-2" value={saring} onChange={(v) => setSaring(v || "all")}
            options={[{ key: "all", label: "Semua jenis", count: semua.length }, ...Object.entries(JENIS).filter(([k]) => jumlah[k]).map(([k, label]) => ({ key: k, label, count: jumlah[k] }))]} />
        )}
        {!items ? <EmptyState kind="loading" what="foto" compact testId="media-loading" />
          : !semua.length ? (
            <div data-testid="media-empty" className={`flex flex-wrap items-center gap-3 rounded-[10px] border border-dashed p-3 text-fs-13 ${atas ? "border-kn-action bg-kn-action-soft" : "border-[color:var(--kn-button-border)] bg-[color:var(--kn-side)]"}`}>
              <span className="kn-modal-icon"><ImageOff size={16} aria-hidden="true" /></span>
              <p className="min-w-[180px] flex-1"><b className="font-semibold">Belum ada foto warna ini.</b>
                {caps.update && <span className="block text-kn-text-2 max-lg:hidden">Tarik fotonya ke sini, atau tekan Unggah foto.</span>}</p>
              {caps.update && <Button icon={Upload} testId="media-upload-button" sibuk={busy} className="max-sm:w-full" onClick={() => pilihBerkas()}>Unggah foto</Button>}
            </div>
          ) : (
            <div className="grid grid-cols-[repeat(auto-fill,minmax(132px,1fr))] gap-3">
              {tampil.map((m) => {
                const i = semua.indexOf(m), utama = cover === m.id, setuju = m.status === "approved";
                return (
                  <figure key={m.id} data-testid={`media-item-${m.id}`} className="min-w-0 overflow-hidden rounded-[10px] border border-kn-divider bg-white">
                    <button type="button" className="relative block aspect-square w-full bg-kn-neutral-soft" aria-label={`Perbesar ${m.filename}`} data-testid={`media-zoom-${m.id}`} onClick={() => setLihat(tampil.indexOf(m))}>
                      <img src={mediaUrl(m.url)} alt={m.filename} loading="lazy" onError={onImageError} className={`h-full w-full object-cover ${m.status === "rejected" ? "opacity-45" : ""}`} />
                      {(m.kind !== "photo" || m.ai) && <span className="absolute bottom-1.5 left-1.5 rounded bg-white px-1.5 py-px text-fs-12 font-semibold text-kn-text">{JENIS[m.kind]}{m.ai ? " AI" : ""}</span>}
                    </button>
                    <figcaption className="flex items-center justify-between gap-1 px-2 py-1.5">
                      <span className="min-w-0" title={m.filename} data-testid={`media-state-${m.id}`}>
                        {utama ? <StatusBadge tone="success" icon="check" label="Utama" />
                          : <span className={`block truncate text-fs-12 font-medium ${setuju ? "text-kn-text-2" : m.status === "rejected" ? "text-kn-danger-text" : "text-kn-warning-text"}`}>{setuju ? "Disetujui" : m.status === "rejected" ? "Ditarik" : "Menunggu tinjauan"}</span>}
                      </span>
                      <RowMenu label={`Pilihan ${m.filename}`} testId={`media-menu-${m.id}`} items={[
                        caps.review && !setuju && { key: "setuju", label: "Setujui untuk sales", icon: Check, testId: `media-approve-${m.id}`, disabled: busy, onClick: patch(m, { status: "approved" }) },
                        caps.update && !utama && { key: "utama", label: "Jadikan foto utama", icon: Star, testId: `media-cover-${m.id}`, disabled: busy || !setuju, title: setuju ? undefined : "Setujui fotonya dulu.", onClick: patch(m, { cover: true }) },
                        caps.update && i > 0 && { key: "kiri", label: "Geser ke kiri", icon: ArrowLeft, testId: `media-left-${m.id}`, disabled: busy, onClick: patch(m, { sort_order: i - 1 }) },
                        caps.update && i < semua.length - 1 && { key: "kanan", label: "Geser ke kanan", icon: ArrowRight, testId: `media-right-${m.id}`, disabled: busy, onClick: patch(m, { sort_order: i + 1 }) },
                        caps.review && m.status !== "rejected" && { key: "tarik", label: "Tarik dari katalog sales", icon: X, testId: `media-reject-${m.id}`, disabled: busy, onClick: patch(m, { status: "rejected" }) },
                        caps.update && { key: "hapus", label: "Hapus foto", icon: Trash2, bahaya: true, testId: `media-delete-${m.id}`, disabled: busy, onClick: () => hapus(m) },
                      ]} />
                    </figcaption>
                  </figure>
                );
              })}
            </div>
          )}
      </Blok>
      {lihat >= 0 && tampil[lihat] && <MediaLightbox items={tampil.map((m) => ({ url: mediaUrl(m.url), filename: m.filename, content_type: m.content_type || "image/jpeg" }))} index={lihat} onClose={() => setLihat(-1)} testId="media-preview-lightbox" />}
      {jendela === "ai" && <BuatMockup items={semua} ai={meta?.ai} onClose={() => setJendela("")} onKirim={(data) => act(() => catalogApi.mockup(product.id, data))} />}
      {jendela === "desain" && <AmbilDesain product={product} onClose={() => setJendela("")} onKirim={(data) => act(() => catalogApi.designMedia(product.id, data))} />}
    </div>
  );
};
