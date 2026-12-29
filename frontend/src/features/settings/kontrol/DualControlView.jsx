/**
 * DualControlView — KF-T6: Pengaturan › Persetujuan › Kontrol dua orang (`docs/blueprint/unit/KF-T6.md`).
 *
 * Satu tabel untuk setiap aturan "pengaju tidak boleh memutuskan sendiri", per lapisan (Semua PT / satu PT):
 * jumlah orang (1/2), batas nominal di atasnya selalu dua orang, dan sumber nilainya. Tombol "Tim kecil" menjadikan
 * semua aksi cukup satu orang pada lapisan terpilih (keputusan pemilik: finance belum tentu dua orang).
 *
 * Baca: `GET /api/kontrol/aturan` (izin `settings.view`). Simpan: `PUT /api/config/values` (banyak butir, SATU
 * alasan) — validasi, wajib-alasan, riwayat, dan jejak audit sama dengan Pusat Pengaturan; tidak ada jalur tulis baru.
 *
 * Pola UI 16 Nov (`docs/blueprint/04_POLA_UI.md` §2.D, pemilik M43): daftar padat, SATU baris per aksi — nama (?) ·
 * jumlah orang ▾ · batas nominal (hanya bila berlaku: aksi bernominal yang "Cukup satu orang") · sumber. G7-L6: ada kepala kolom, dan garis "—" diganti kalimat. Tanpa baris
 * gema "Rp 0" di bawah isian; paragraf pengantar pindah ke ikon ?; satu tombol Simpan di bilah simpan bawah.
 *
 * G2-C1 (keputusan pemilik M7 b dan O0-1) — bagian "Memutuskan dokumen sendiri" (dulu "Pengecualian Admin"): siapa yang
 * boleh memutus dokumennya sendiri ditentukan IZIN "Memutuskan Dokumen Sendiri" per aksi (Peran & Hak Akses; bawaan
 * Admin) dan aturan satu-satunya pemegang izin di PT, bukan nama peran. Tiga baris: izin berlaku
 * (`kontrol.admin_boleh_sendiri`), satu-satunya pemegang izin (`kontrol.satu_pemegang_boleh_sendiri`), daftar aksi yang
 * selalu dua orang (`kontrol.admin_tetap_dua_orang`).
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { ChevronDown, ChevronRight, Eye, MapPin, Save, Users } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm, askReason } from "../../../services/confirmService";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import ListToolbar from "../../../components/ListToolbar";
import KNSelect from "../../../components/KNSelect";
import LoadingLine from "../../../components/LoadingLine";
import { bentrokDari } from "../../../utils/simpanUsang";
import MoneyInput from "../../../components/MoneyInput";
import OkNotice from "../../../components/OkNotice";
import { HelpTip } from "../../../components/ListPageParts";
import { entityOptions, entityShortById } from "../../../utils/entityLabel";
import { parseDecimal } from "../../../utils/decimalInput";
import { formatCurrency } from "../../../utils/formatters";
import { openConfig } from "../config/configDeepLink";   // G5-C R1 — batas per lokasi di kartu pengaturannya

export const SEMUA_PT = "all";
/** PP-14 — dokumen yang dipecah kecil-kecil supaya tidak lewat batas. */
const OPSI_HITUNG = [{ value: "dokumen", label: "Per dokumen" }, { value: "pemasok_hari", label: "Per pemasok per hari" }];
const OPSI_ORANG = [{ value: "1", label: "Cukup satu orang" }, { value: "2", label: "Selalu dua orang" }];

/** Label sumber nilai — tanpa istilah teknis (L1). */
export function sumberLabel(sumber, layerAll) {
  if (sumber === "entity") return "Aturan PT ini";
  if (sumber === "global") return layerAll ? "Aturan semua PT" : "Mengikuti semua PT";
  return "Bawaan";
}
/** Warna lencana sumber = warna lapisan Pusat Pengaturan (bawaan abu · grup biru · PT ungu). */
const SUMBER_TONE = { entity: "badge-purple", global: "badge-blue" };

const BANTUAN = "Atur aksi mana yang harus diputuskan orang lain selain pengajunya. \"Cukup satu orang\" berarti pengaju "
  + "boleh memutuskan dokumennya sendiri; di atas batas nominal, dokumen selalu butuh orang kedua (0 = tanpa batas). "
  + "\"Selalu dua orang\" berarti selalu orang lain yang memutuskan, berapa pun nilainya.";

/** Penjelasan satu baris aksi (ikon ? di nama) — kalimat dampak yang sama dengan registri pengaturan. */
export function bantuanAksi(r) {
  return `Selalu dua orang: pengaju “${r.label}” tidak bisa memutuskannya sendiri — rekan lain yang berwenang yang `
    + `memutuskan. Cukup satu orang: pengaju boleh memutuskan sendiri${r.punya_nominal
      ? ", kecuali nilainya di atas batas nominal (0 = tanpa batas)." : "."}`;
}

/** Batas nominal hanya berlaku untuk aksi bernominal yang "Cukup satu orang" (dua orang = selalu dua orang). */
export const batasBerlaku = (r, minOrang) => Boolean(r.punya_nominal) && String(minOrang) === "1";

/** Butir `PUT /api/config/values` dari perubahan layar (dipakai tombol simpan & uji). */
export function itemsPerubahan(data, draft, layer, reason) {
  const scope = layer === SEMUA_PT ? { scope_type: "global", scope_id: "" } : { scope_type: "entity", scope_id: layer };
  const out = [];
  const push = (key, value, dilihat) => out.push({ key, value, reason, ...scope, ...(dilihat === undefined ? {} : { dilihat }) });   // P1-C
  (data?.rows || []).forEach((r) => {
    const d = draft.rows[r.aksi] || {};
    if (d.min_orang !== undefined && d.min_orang !== r.min_orang) push(r.kunci_min_orang, d.min_orang, r.min_orang);
    const batas = d.batas_nominal === undefined ? null : (parseDecimal(d.batas_nominal) || 0);
    if (r.punya_nominal && batas !== null && batas !== Number(r.batas_nominal || 0)) push(r.kunci_batas, batas, r.batas_tersimpan ?? r.batas_nominal);
  });
  if (draft.admin_boleh_sendiri !== undefined && draft.admin_boleh_sendiri !== data?.admin_boleh_sendiri) {
    push("kontrol.admin_boleh_sendiri", draft.admin_boleh_sendiri, data?.admin_boleh_sendiri);
  }
  if (draft.satu_pemegang_boleh_sendiri !== undefined
    && draft.satu_pemegang_boleh_sendiri !== !!data?.satu_pemegang_boleh_sendiri) {
    push("kontrol.satu_pemegang_boleh_sendiri", draft.satu_pemegang_boleh_sendiri, data?.satu_pemegang_boleh_sendiri);
  }
  if (draft.batas_dihitung !== undefined && draft.batas_dihitung !== data?.batas_dihitung) push("kontrol.batas_dihitung", draft.batas_dihitung, data?.batas_dihitung);
  if (draft.pengubah_po_dihitung !== undefined && draft.pengubah_po_dihitung !== !!data?.pengubah_po_dihitung) {
    push("kontrol.pengubah_po_dihitung", draft.pengubah_po_dihitung, data?.pengubah_po_dihitung);
  }
  if (draft.admin_tetap_dua_orang !== undefined) {
    const a = [...draft.admin_tetap_dua_orang].sort().join("|");
    if (a !== [...(data?.admin_tetap_dua_orang || [])].sort().join("|")) {
      push("kontrol.admin_tetap_dua_orang", draft.admin_tetap_dua_orang, data?.admin_tetap_dua_orang);
    }
  }
  return out;
}

const KOSONG = { rows: {} };

export default function DualControlView({ selectedEntity, entities = [] }) {
  const awal = selectedEntity && selectedEntity !== SEMUA_PT ? selectedEntity : SEMUA_PT;
  const [layer, setLayer] = useState(awal);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [draft, setDraft] = useState(KOSONG);
  const [busy, setBusy] = useState(false);
  const [ok, setOk] = useState("");
  const [adminOpen, setAdminOpen] = useState(false);

  const layerAll = layer === SEMUA_PT;
  const namaLapisan = layerAll ? "Semua PT" : entityShortById(entities, layer, "PT terpilih");
  const opsiLapisan = useMemo(() => [{ value: SEMUA_PT, label: "Semua PT" },
    ...entityOptions(entities).filter((o) => o.value && o.value !== SEMUA_PT)], [entities]);

  // `diam` (P1-C) — aturannya dibaca ulang sesudah simpanan ditolak; pilihan yang belum tersimpan tetap ada.
  const load = useCallback(async ({ diam } = {}) => {
    setLoading(true);
    setError(null);
    try {
      const params = layerAll ? {} : { entity_id: layer };
      const r = await axios.get(`${API}/kontrol/aturan`, { params });
      setData(r.data);
      if (diam !== true) setDraft(KOSONG);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [layer, layerAll]);

  useEffect(() => { load(); }, [load]);

  const canEdit = !!data?.can_edit;
  const nilai = (r, f) => (draft.rows[r.aksi] || {})[f] ?? r[f];
  const ubahBaris = (aksi, patch) => {
    setOk("");
    setDraft((d) => ({ ...d, rows: { ...d.rows, [aksi]: { ...(d.rows[aksi] || {}), ...patch } } }));
  };
  const adminBoleh = draft.admin_boleh_sendiri ?? data?.admin_boleh_sendiri;
  const satuPemegang = draft.satu_pemegang_boleh_sendiri ?? !!data?.satu_pemegang_boleh_sendiri;
  const adminTetap = draft.admin_tetap_dua_orang ?? data?.admin_tetap_dua_orang ?? [];
  const perubahan = itemsPerubahan(data, draft, layer, "");

  const kirim = async (items) => {
    setBusy(true);
    setError(null);
    try {
      await axios.put(`${API}/config/values`, { items });
      setOk("Aturan kontrol dua orang tersimpan.");
      await load();
    } catch (e) {
      if (bentrokDari(e)) await load({ diam: true });
      setError(e);
    } finally {
      setBusy(false);
    }
  };

  const simpan = async () => {
    if (!perubahan.length) return;
    const reason = await askReason({
      title: "Simpan aturan kontrol dua orang",
      message: `${perubahan.length} perubahan untuk ${namaLapisan}. Tulis alasan perubahan (tercatat di riwayat).`,
      confirmLabel: "Simpan perubahan", testId: "dual-save-confirm",
    });
    if (!reason) return;
    await kirim(itemsPerubahan(data, draft, layer, reason));
  };

  const timKecil = async () => {
    const reason = await askReason({
      title: "Tim kecil: semua cukup satu orang",
      message: `Semua aksi untuk ${namaLapisan} akan cukup diputuskan satu orang. Batas nominal tidak diubah. Lanjutkan?`,
      confirmLabel: "Lanjutkan", testId: "dual-small-team-confirm",
    });
    if (!reason) return;
    const scope = layerAll ? { scope_type: "global", scope_id: "" } : { scope_type: "entity", scope_id: layer };
    await kirim((data?.rows || []).map((r) => ({ key: r.kunci_min_orang, value: "1", reason, ...scope, dilihat: r.min_orang })));
  };

  const batal = async () => {
    if (await askConfirm({ title: "Buang perubahan?", message: "Perubahan yang belum disimpan akan hilang.",
      confirmLabel: "Buang", testId: "dual-discard-confirm" })) setDraft(KOSONG);
  };

  // G5-C R1 (T2 M3) — batas berlapis LOKASI (server `batas_per_lokasi`, mis. pengeluaran kas kecil): tab ini hanya
  // lapisan Semua PT / satu PT, jadi barisnya menautkan kartu Pusat Pengaturan yang punya panel "Atur per lokasi".
  const kolomBatas = (r) => {
    const isi = kolomBatasIsi(r);
    if (!r.batas_per_lokasi || !batasBerlaku(r, nilai(r, "min_orang"))) return isi;
    return (
      <>
        {isi}
        <button type="button" className="link-button ml-2 whitespace-nowrap" data-testid={`dual-limit-loc-${r.aksi}`}
          title="Batas bisa dibedakan per lokasi rekening — diatur di kartu pengaturannya"
          onClick={() => openConfig({ key: r.kunci_batas })}>
          <MapPin size={12} aria-hidden="true" /> Per lokasi</button>
      </>
    );
  };
  // Kolom batas: isian hanya bila berlaku; selain itu kalimat yang menjawab "siapa yang memutuskan" (dulu "—").
  const kolomBatasIsi = (r) => {
    if (!batasBerlaku(r, nilai(r, "min_orang"))) {
      return (
        <span className="text-kn-text-2" data-testid={`dual-limit-${r.aksi}`}>
          {String(nilai(r, "min_orang")) === "1" ? "Pengaju boleh memutuskan sendiri"
            : r.punya_nominal ? "Orang lain, berapa pun nilainya" : "Orang lain yang memutuskan"}
        </span>
      );
    }
    if (!canEdit) {
      const batas = Number(r.batas_nominal || 0);
      return (
        <span data-testid={`dual-limit-${r.aksi}`}>
          {batas > 0 ? `Dua orang bila di atas ${formatCurrency(batas)}` : "Pengaju boleh memutuskan sendiri, tanpa batas nilai"}
        </span>
      );
    }
    return (
      <span className="cfg-dual-amount">
        <span className="whitespace-nowrap">Dua orang bila di atas</span>
        <span className="cfg-dual-money">
          <MoneyInput value={nilai(r, "batas_nominal")} disabled={busy} showPreview={false}
            aria-label={`${r.label}: dua orang bila di atas (Rp), 0 berarti tanpa batas`}
            onChange={(v) => ubahBaris(r.aksi, { batas_nominal: v })} testId={`dual-limit-${r.aksi}`} />
        </span>
      </span>
    );
  };

  const bagian = data?.bagian || [];
  const jumlahTetap = adminTetap.filter((a) => (data?.rows || []).some((r) => r.aksi === a)).length;
  return (
    <div className="cfg-hub cfg-group-view" data-testid="dual-control-view">
      <ListToolbar testId="dual-bilah" count={data ? `${data.rows.length} aksi` : ""}
        actions={canEdit ? (
          <Button icon={Users} onClick={timKecil} disabled={busy || loading} testId="dual-small-team"
            title="Semua aksi cukup diputuskan satu orang">Tim kecil</Button>
        ) : null}>
        <span className="cfg-scope-box" data-testid="dual-scope-box">
          <span className="cfg-scope-caption">Berlaku untuk</span>
          <KNSelect value={layer} onValueChange={(v) => { setOk(""); setLayer(v || SEMUA_PT); }} options={opsiLapisan}
            className="field cfg-select-sm" data-testid="dual-scope" aria-label="Berlaku untuk" />
        </span>
        <HelpTip text={BANTUAN} testId="dual-help" label="Tentang kontrol dua orang" />
      </ListToolbar>

      {error ? <ErrorNotice message={error} onRetry={load} testId="dual-error" /> : null}
      {ok ? <OkNotice message={ok} testId="dual-ok" /> : null}
      {loading && !data ? <LoadingLine text="Memuat aturan kontrol dua orang…" testId="dual-loading" /> : null}
      {data && !canEdit ? (
        <p className="cfg-readonly-line" data-testid="dual-readonly">
          <Eye size={13} aria-hidden="true" />
          Anda dapat melihat aturan ini, tetapi tidak dapat mengubahnya{layerAll ? " untuk semua PT." : "."}
        </p>
      ) : null}

      {data ? (
        <>
          {bagian.map((b) => {
            const baris = data.rows.filter((r) => r.bagian === b);
            if (!baris.length) return null;
            return (
              <section key={b} className="cfg-section" data-testid={`dual-section-${b}`}>
                <h4 className="cfg-section-title">{b}</h4>
                <div className="cfg-rows">
                  <div className="cfg-dual-row cfg-dual-head" aria-hidden="true" data-testid={`dual-head-${b}`}>
                    <span>Aksi</span><span>Berapa orang</span><span>Siapa yang memutuskan</span><span className="cfg-dual-source">Asal aturan</span>
                  </div>
                  {baris.map((r) => (
                    <div key={r.aksi} className="cfg-dual-row" data-testid={`dual-row-${r.aksi}`}>
                      <span className="cfg-row-name">
                        <span className="cfg-row-title">{r.label}</span>
                        <HelpTip text={bantuanAksi(r)} testId={`dual-help-${r.aksi}`} label={`Tentang ${r.label}`} />
                      </span>
                      <KNSelect value={nilai(r, "min_orang")} options={OPSI_ORANG} disabled={!canEdit || busy}
                        onValueChange={(v) => ubahBaris(r.aksi, { min_orang: v })} aria-label={`${r.label}: jumlah orang`}
                        className="field cfg-select-sm" data-testid={`dual-min-${r.aksi}`} />
                      <span className="cfg-dual-limit">{kolomBatas(r)}</span>
                      <span className="cfg-dual-source">
                        <span className={SUMBER_TONE[r.sumber] || "badge-muted"} title="Asal nilai yang berlaku sekarang"
                          data-testid={`dual-source-${r.aksi}`}>{sumberLabel(r.sumber, layerAll)}</span>
                      </span>
                    </div>
                  ))}
                </div>
              </section>
            );
          })}

          {data.batas_dihitung ? (
            <section className="cfg-section" data-testid="dual-hitung">
              <h4 className="cfg-section-title">Cara batas dan pengaju dihitung</h4>
              <div className="cfg-rows">
                <div className="cfg-row">
                  <span className="cfg-row-name">
                    <span className="cfg-row-title">Batas nominal dihitung</span>
                    <HelpTip text={"Per dokumen: tiap dokumen dibandingkan sendiri ke batasnya. Per pemasok per hari: nilai semua dokumen ke pemasok "
                      + "yang sama hari itu dijumlah dulu, jadi tiga kontrabon Rp 900.000 dengan batas Rp 1.000.000 butuh orang kedua mulai yang kedua. "
                      + "Berlaku untuk kontrabon, bayar hutang, tagihan biaya, dan persetujuan PO."}
                      testId="dual-hitung-help" label="Tentang cara batas dihitung" />
                  </span>
                  <span className="w-full shrink-0 sm:w-56">
                    <KNSelect value={draft.batas_dihitung ?? data.batas_dihitung} options={OPSI_HITUNG} disabled={!canEdit || busy} aria-label="Batas nominal dihitung"
                      onValueChange={(v) => { setOk(""); setDraft((d) => ({ ...d, batas_dihitung: v })); }} className="field cfg-select-sm" data-testid="dual-batas-dihitung" />
                  </span>
                </div>
                <div className="cfg-row">
                  <span className="cfg-row-name">
                    <label className="cfg-row-title" htmlFor="dual-pengubah-po">Pengubah PO tidak menyetujui perubahannya sendiri</label>
                    <HelpTip text={"Bila dicentang, orang yang mengubah harga, jumlah, atau pemasok PO dihitung sebagai pengaju, sama dengan pembuatnya."}
                      testId="dual-pengubah-po-help" label="Tentang pengubah PO" />
                  </span>
                  <input type="checkbox" id="dual-pengubah-po" checked={draft.pengubah_po_dihitung ?? !!data.pengubah_po_dihitung} disabled={!canEdit || busy}
                    data-testid="dual-pengubah-po" onChange={(e) => { setOk(""); setDraft((d) => ({ ...d, pengubah_po_dihitung: e.target.checked })); }} />
                </div>
              </div>
            </section>
          ) : null}

          <section className="cfg-section" data-testid="dual-admin">
            <h4 className="cfg-section-title">Memutuskan dokumen sendiri</h4>
            <div className="cfg-rows">
              <div className="cfg-row">
                <span className="cfg-row-name">
                  <label className="cfg-row-title" htmlFor="dual-admin-self">Izin memutuskan dokumen sendiri berlaku</label>
                  <HelpTip text={"Bila dicentang, peran yang diberi izin \u201cMemutuskan Dokumen Sendiri\u201d untuk suatu aksi "
                    + "(bawaan peran Admin; diatur di Peran & Hak Akses) boleh memutuskan dokumen yang ia ajukan sendiri. "
                    + "Tiap kejadian dicatat di jejak persetujuan."}
                    testId="dual-admin-self-help" label="Tentang izin memutuskan dokumen sendiri" />
                </span>
                <input type="checkbox" id="dual-admin-self" checked={!!adminBoleh} disabled={!canEdit || busy}
                  data-testid="dual-admin-self"
                  onChange={(e) => { setOk(""); setDraft((d) => ({ ...d, admin_boleh_sendiri: e.target.checked })); }} />
              </div>
              <div className="cfg-row">
                <span className="cfg-row-name">
                  <label className="cfg-row-title" htmlFor="dual-single-holder">Satu-satunya pemegang izin di PT boleh memutus</label>
                  <HelpTip text={"Bila dicentang, orang yang menjadi satu-satunya pemegang izin memutus suatu aksi di PT ini boleh "
                    + "memutuskan dokumen yang ia ajukan sendiri. Bila ada dua orang atau lebih yang berizin, tetap orang "
                    + "kedua yang memutuskan. Tiap kejadian dicatat di jejak persetujuan."}
                    testId="dual-single-holder-help" label="Tentang satu-satunya pemegang izin" />
                </span>
                <input type="checkbox" id="dual-single-holder" checked={!!satuPemegang} disabled={!canEdit || busy}
                  data-testid="dual-single-holder"
                  onChange={(e) => {
                    setOk("");
                    setDraft((d) => ({ ...d, satu_pemegang_boleh_sendiri: e.target.checked }));
                  }} />
              </div>
              <div>
                <div className="cfg-row">
                  <button type="button" className="cfg-card-toggle" aria-expanded={adminOpen}
                    aria-label="Buka daftar aksi yang selalu dua orang" data-testid="dual-admin-keep-toggle"
                    onClick={() => setAdminOpen((v) => !v)}>
                    {adminOpen ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  </button>
                  <span className="cfg-row-name">
                    <span className="cfg-row-title">Aksi yang selalu dua orang</span>
                    <HelpTip text={"Untuk aksi yang dicentang, pengaju tidak pernah memutuskan dokumennya sendiri: izin memutuskan "
                      + "dokumen sendiri dan aturan satu-satunya pemegang izin tidak berlaku."}
                      testId="dual-admin-keep-help" label="Tentang daftar aksi yang selalu dua orang" />
                  </span>
                  <span className="cfg-row-val" data-testid="dual-admin-keep-count">
                    {adminBoleh || satuPemegang ? `${jumlahTetap} aksi`
                      : "tidak berlaku, semua aksi mengikuti aturan dua orang"}
                  </span>
                  <Button kecil onClick={() => setAdminOpen((v) => !v)} testId="dual-admin-keep-open">
                    {adminOpen ? "Tutup" : (canEdit ? "Ubah" : "Lihat")}</Button>
                </div>
                {adminOpen ? (
                  <div className="cfg-row-body cfg-check-grid" data-testid="dual-admin-keep-list">
                    {data.rows.map((r) => (
                      <label key={r.aksi} className="cfg-check">
                        <input type="checkbox" checked={adminTetap.includes(r.aksi)} disabled={!canEdit || busy}
                          data-testid={`dual-admin-keep-${r.aksi}`}
                          onChange={(e) => {
                            setOk("");
                            const next = e.target.checked ? [...adminTetap, r.aksi] : adminTetap.filter((x) => x !== r.aksi);
                            setDraft((d) => ({ ...d, admin_tetap_dua_orang: next }));
                          }} />
                        {r.label}
                      </label>
                    ))}
                  </div>
                ) : null}
              </div>
            </div>
          </section>

          {canEdit ? (
            <div className="cfg-savebar" data-testid="dual-savebar">
              {perubahan.length ? (
                <span className="text-fs-12 text-kn-warning-text" data-testid="dual-dirty-count">
                  {perubahan.length} perubahan belum disimpan
                </span>
              ) : null}
              <Button kecil onClick={batal} disabled={!perubahan.length || busy} testId="dual-discard">Buang perubahan</Button>
              <Button jenis="utama" kecil icon={Save} onClick={simpan} disabled={!perubahan.length || busy} sibuk={busy}
                testId="dual-save">Simpan perubahan</Button>
            </div>
          ) : null}
        </>
      ) : null}
    </div>
  );
}
