import { AlertTriangle, Archive, Building2, ChevronDown, Check, Eye, Lock, MapPin, Search, Star } from "lucide-react";
import { useState, useRef, useEffect, useMemo } from "react";

import { useEscapeClose } from "../utils/escapeLayers";
import { entityShort, entityFull } from "../utils/entityLabel";
import { locationLabel, locationOptions, useLocationScopeSummary } from "./LocationScopeBar";

/**
 * EntitySwitcher — SATU tombol di bilah atas untuk "data siapa yang sedang dilihat": PT (dan lokasi gudang bagi akun yang
 * mengurus gudang), mis. "Sukacita · Semua gudang ▾" (rancangan Des 2026; dulu dua tombol + label peran).
 *
 * Yang dijamin (semuanya cacat nyata yang pernah terjadi):
 *  1. **Hanya PT aktif & yang diizinkan** yang bisa dipilih; PT terarsip terpisah dan bertanda "baca saja".
 *  2. **PT utama (home) ditandai** "Utama" supaya staf lintas-PT tahu tempat kerja bawaannya.
 *  3. **Pencarian muncul otomatis bila > 8 PT.**
 *  4. **"Semua PT" bertanda "hanya lihat"** — mode itu tidak bisa membuat dokumen (`entity_write_guard.py`).
 *  5. **Cakupan lokasi selalu terbaca** di tombolnya; lokasi kerja yang belum diatur bertanda segitiga + anjuran.
 *
 * Props: entities · archived · value · onChange · canSwitch · homeEntityId · lokasi `{ value, onChange, entityKey, quiet }`
 * (kosong = akun tanpa urusan gudang) · hanyaLokasi (G3-A: akun yang bekerja per gudang — tanpa nama dan pilihan PT, bilah
 * atas hanya menyebut gudangnya).
 */
const SEARCH_THRESHOLD = 8;

export default function EntitySwitcher({ lokasi = null, ...props }) {
  if (props.hanyaLokasi && !lokasi) return null;
  return lokasi ? <DenganLokasi lokasi={lokasi} {...props} /> : <Pemilih {...props} />;
}

function DenganLokasi({ lokasi, ...props }) {
  const sendiri = useLocationScopeSummary(lokasi.value, lokasi.entityKey, lokasi.ringkasan === undefined);
  const summary = lokasi.ringkasan === undefined ? sendiri : lokasi.ringkasan;   // App sudah memuatnya untuk seluruh layar gudang
  if (props.hanyaLokasi && !summary?.view) return null;
  return <Pemilih {...props} lokasi={summary?.view ? { ...lokasi, summary } : null} />;
}

/** "Rancamalang · Gudang Woven": di HP cukup nama gudangnya (`entity-lokasi-awal` disembunyikan), supaya tidak terpotong. */
const NamaLokasi = ({ nama }) => {
  const i = nama.indexOf(" · ");
  return i < 0 ? nama : <span className="min-w-0 truncate" title={nama}><span className="entity-lokasi-awal">{nama.slice(0, i + 3)}</span>{nama.slice(i + 3)}</span>;
};

const Pilihan = ({ aktif, testId, onClick, icon: Icon, children }) => (
  <button type="button" role="option" aria-selected={aktif} data-testid={testId}
    className={`entity-switcher-item ${aktif ? "active" : ""}`} onClick={onClick}>
    <span className="flex min-w-0 items-center gap-2">
      <Icon size={14} className="shrink-0" aria-hidden="true" />
      <span className="truncate">{children}</span>
    </span>
    {aktif && <Check size={14} className="shrink-0" aria-hidden="true" />}
  </button>
);

function Pemilih({ entities = [], archived = [], value = "all", onChange, canSwitch = true, homeEntityId = "", lokasi = null, hanyaLokasi = false }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const ref = useRef(null);

  useEscapeClose(open, () => setOpen(false));
  useEffect(() => {
    const onClick = (e) => { if (ref.current && !ref.current.contains(e.target)) setOpen(false); };
    document.addEventListener("mousedown", onClick);
    return () => document.removeEventListener("mousedown", onClick);
  }, []);
  useEffect(() => { if (!open) setQ(""); }, [open]);

  // E1.5 — PT terarsip TIDAK boleh bisa dipilih (server pun menolaknya 403).
  const selectable = useMemo(
    () => (entities || []).filter((e) => e && e.status !== "archived" && !e.write_locked), [entities]);
  const active = selectable.find((e) => e.id === value) || entities.find((e) => e.id === value)
    || archived.find((e) => e.id === value) || (canSwitch ? null : selectable[0] || entities[0]);
  const archivedActive = archived.some((e) => e.id === value);
  const viewAll = canSwitch && value === "all";
  const namaPt = !hanyaLokasi;
  const label = viewAll ? "Semua PT" : entityShort(active, "PT");

  const lokasiOpsi = lokasi ? locationOptions(lokasi.summary) : [];
  const lokasiKini = lokasi?.summary.view.choice || "";
  const lokasiBelum = lokasi?.summary.view.mode === "unset";
  const semuaGudang = ["unset", "all"].includes(lokasi?.summary.view.mode);
  const bisaBuka = canSwitch || lokasiOpsi.length > 1;
  const isi = (
    <>
      {!namaPt ? <MapPin size={14} aria-hidden="true" /> : viewAll ? <Eye size={14} aria-hidden="true" /> : <Building2 size={14} aria-hidden="true" />}
      {namaPt && <span className="entity-switcher-label">{label}</span>}
      {(viewAll || archivedActive) && (
        <span className="entity-switcher-ro-tag" data-testid="entity-switcher-readonly-tag">{archivedActive ? "arsip · baca saja" : "hanya lihat"}</span>
      )}
      {lokasi && (
        <span className="entity-switcher-lokasi" data-semua={(namaPt && semuaGudang) || undefined} data-testid="location-scope-bar-label">
          {namaPt && <span aria-hidden="true">· </span>}{semuaGudang ? "Semua gudang" : <NamaLokasi nama={locationLabel(lokasi.summary)} />}
          {lokasiBelum && !lokasi.quiet && <AlertTriangle size={14} className="text-kn-warning-text" aria-label="Lokasi kerja belum diatur" />}
          {lokasi.summary.restricted && <Lock size={12} aria-label="dibatasi" />}
        </span>
      )}
      {bisaBuka && <ChevronDown size={14} className={`shrink-0 transition-transform ${open ? "rotate-180" : ""}`} aria-hidden="true" />}
    </>
  );

  if (!bisaBuka) {
    return (
      <div className="entity-switcher" data-testid="entity-switcher-locked">
        <div className="entity-switcher-trigger" title={namaPt ? `Anda bekerja di ${label}` : `Gudang: ${semuaGudang ? "semua gudang" : locationLabel(lokasi.summary)}`} style={{ cursor: "default" }}>{isi}</div>
      </div>
    );
  }

  const term = q.trim().toLowerCase();
  const filtered = term
    ? selectable.filter((e) => `${e.legal_name || ""} ${e.short_name || ""} ${e.doc_prefix || ""} ${e.city || ""}`.toLowerCase().includes(term))
    : selectable;
  const pilih = (id) => { onChange?.(id); setOpen(false); };

  return (
    <div className="entity-switcher" ref={ref} data-testid={canSwitch ? undefined : "entity-switcher-locked"}>
      <button type="button" data-testid={canSwitch ? "entity-switcher" : "location-scope-bar-trigger"}
        className={`entity-switcher-trigger${viewAll ? " entity-switcher-readonly" : ""}`}
        onClick={() => setOpen((v) => !v)} aria-haspopup="listbox" aria-expanded={open}
        title={viewAll ? "Semua PT hanya untuk melihat. Pilih satu PT untuk membuat data." : canSwitch ? "Pilih PT dan gudang" : "Pilih gudang"}>
        {isi}
      </button>
      {open && (
        <div className="entity-switcher-menu" role="listbox" data-testid="entity-switcher-menu">
          {canSwitch && (
            <>
              {selectable.length > SEARCH_THRESHOLD && (
                <div className="entity-switcher-search">
                  <Search size={14} className="shrink-0" aria-hidden="true" />
                  <input data-testid="entity-switcher-search" autoFocus value={q} onChange={(e) => setQ(e.target.value)}
                    aria-label="Cari PT" placeholder={`Cari di ${selectable.length} PT`} />
                </div>
              )}
              <Pilihan aktif={viewAll} testId="entity-option-all" icon={Eye} onClick={() => pilih("all")}>
                Semua PT<span className="entity-tag entity-tag-ro">hanya lihat</span>
              </Pilihan>
              {filtered.length === 0 && (
                <p className="entity-switcher-empty" data-testid="entity-switcher-empty">Tidak ada PT yang cocok.</p>
              )}
              {filtered.map((opt) => (
                <Pilihan key={opt.id} aktif={value === opt.id} testId={`entity-option-${opt.id}`} icon={Building2} onClick={() => pilih(opt.id)}>
                  {entityFull(opt)}
                  {opt.type ? <span className="entity-tag">{opt.type}</span> : null}
                  {(opt.is_home || opt.id === homeEntityId) && (
                    <span className="entity-tag entity-tag-home" data-testid={`entity-home-tag-${opt.id}`}><Star size={10} aria-hidden="true" /> Utama</span>
                  )}
                </Pilihan>
              ))}
              {archived.length > 0 && !term && (
                <div data-testid="entity-switcher-archived">
                  <p className="entity-switcher-kepala">Terarsip</p>
                  {archived.map((opt) => (
                    <Pilihan key={opt.id} aktif={value === opt.id} testId={`entity-option-archived-${opt.id}`} icon={Archive} onClick={() => pilih(opt.id)}>
                      {entityFull(opt)}<span className="entity-tag entity-tag-ro">baca saja</span>
                    </Pilihan>
                  ))}
                </div>
              )}
            </>
          )}
          {lokasi && lokasiOpsi.length > 0 && !term && (
            <div data-testid="location-scope-bar-menu">
              <p className="entity-switcher-kepala">Gudang</p>
              {lokasiBelum && (
                <p className="entity-switcher-empty" data-testid="location-scope-bar-unset-hint">
                  Lokasi kerja Anda belum diatur, jadi semua lokasi tampil. Admin mengaturnya di Pengaturan › Pengguna.
                </p>
              )}
              {lokasiOpsi.map((o) => (
                <Pilihan key={o.value || "home"} aktif={o.value === lokasiKini} testId={`location-scope-bar-opt-${o.value || "home"}`} icon={MapPin}
                  onClick={() => { setOpen(false); if (o.value !== lokasiKini) lokasi.onChange?.(o.value); }}>{o.label}</Pilihan>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
