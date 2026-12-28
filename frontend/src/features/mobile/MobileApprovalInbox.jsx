/**
 * MobileApprovalInbox — tab Persetujuan di HP: semua jenis yang menunggu dalam satu daftar, dikelompokkan per jenis.
 * Ketuk satu baris = keterangannya terbuka dengan Tolak dan Setujui; dokumen yang butuh isian lain punya jalan ke layarnya.
 *
 * Fase 3 · P7 (D-07/D-27) — harga & pesanan khusus memakai dialog `services/approvalDecisions` (SAMA dengan komputer):
 * setuju dengan catatan opsional (bawaan "Disetujui dari HP"), tolak dengan alasan ≥ 5 huruf (K-14), pesan hasil berantai.
 * Bila ringkasan antrean tidak terbaca akun ini, daftarnya = harga khusus + pesanan khusus + antrean lintas tahap yang bisa
 * diputusnya. `pending` = hasil `usePendingApprovals` milik aplikasi induk (lonceng memakai daftar yang sama).
 */
import { useCallback, useEffect, useState } from "react";
import { Check, ChevronDown, ExternalLink, X } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import AttachmentGallery from "../../components/AttachmentThumb";
import Button from "../../components/Button";
import EmptyState from "../../components/EmptyState";
import ErrorNotice from "../../components/ErrorNotice";
import FilterSelect from "../../components/FilterSelect";
import OkNotice from "../../components/OkNotice";
import SearchInput from "../../components/SearchInput";
import { formatCurrency, formatQty } from "../../utils/formatters";
import { apiErrorText, isForbiddenError } from "../../utils/apiError";
import { approvePrice, approveSpecialOrder, decisionErrorText, rejectPrice, rejectSpecialOrder } from "../../services/approvalDecisions";
import ApprovalDecisionModal from "../approvals/ApprovalDecisionModal";
import MyApprovalDecisionModal from "../approvals/MyApprovalDecisionModal";
import JendelaKendala, { terhenti, teruskanTerhenti } from "../manager/JendelaKendala";
import { lamaTunggu, nadaTunggu, namaAntrean, putuskanBaris } from "../approvals/queueActions";
import { actorLabel } from "../../utils/actorLabel";
import { BatasHarga, buktiHarga } from "../sales/priceApprovals/PriceApprovalDetail";
import { discountInfo } from "../sales/priceApprovals/priceApprovalText";
import { barisHarga, barisKhusus, barisPapan, barisTahap, metaDokumen } from "./persetujuanHp";
import { NoBreakNumbers } from "./notifText";

const asList = (d) => (Array.isArray(d) ? d : d?.items || []);
const SPECIAL_WAITING = ["pending_approval", "submitted", "pending"];
// UAT 24 Okt (audit UI tahap 2, G5-08) — "tidak punya akses" dibedakan dari "tidak ada yang menunggu".
const loadErr = (e, what) => (isForbiddenError(e) ? `Anda tidak punya akses ke ${what}.` : apiErrorText(e, `${what} tidak bisa dimuat.`));

/**
 * Daftar harga khusus & pesanan khusus yang menunggu — dipakai tab Persetujuan DAN lonceng (lencana "Putuskan di HP" hanya
 * untuk dokumen yang memang ada di daftar ini). Hanya memuat daftar yang boleh diputus akun ini.
 */
export function usePendingApprovals({ canPrice = true, canSpecial = true } = {}) {
  const [prices, setPrices] = useState(canPrice ? null : []);
  const [specials, setSpecials] = useState(canSpecial ? null : []);
  const [errors, setErrors] = useState({});
  const reload = useCallback(() => {
    if (canPrice) {
      axios.get(`${API}/price-approvals`, { params: { status: "pending" } })
        .then((r) => { setPrices(asList(r.data).filter((p) => p.status === "pending")); setErrors((x) => ({ ...x, price: "" })); })
        .catch((e) => { setPrices([]); setErrors((x) => ({ ...x, price: loadErr(e, "harga khusus") })); });
    }
    if (canSpecial) {
      axios.get(`${API}/special-orders`, { params: { status: "pending_approval" } })
        .then((r) => { setSpecials(asList(r.data).filter((s) => SPECIAL_WAITING.includes(s.status))); setErrors((x) => ({ ...x, special: "" })); })
        .catch((e) => { setSpecials([]); setErrors((x) => ({ ...x, special: loadErr(e, "pesanan khusus") })); });
    }
  }, [canPrice, canSpecial]);
  useEffect(reload, [reload]);
  return { prices, specials, errors, reload, loading: prices === null || specials === null };
}

const AWALAN = { price: "mo-price", special_order: "mo-special", po_custom: "mo-queue" };
const awalan = (b) => AWALAN[b.jenis] || "mo-queue";
const DIALOG = { harga: { ya: approvePrice, tidak: rejectPrice }, khusus: { ya: approveSpecialOrder, tidak: rejectSpecialOrder } };

/** Keterangan yang dibutuhkan untuk memutus, tampil saat barisnya dibuka. */
function Keterangan({ b }) {
  if (b.jenis === "price" && b.dok) {
    const p = b.dok;
    const d = discountInfo(p.discount_percent ?? (p.normal_price ? ((p.normal_price - p.requested_price) / p.normal_price) * 100 : 0));
    return (
      <div className="kn-hp-support grid gap-1">
        <p>Minta <b className="text-kn-text">{formatCurrency(p.requested_price)}</b> dari harga normal {formatCurrency(p.normal_price)}{b.satuan}{d ? <span className="text-kn-warning-text"> ({d.long})</span> : ""}</p>
        <BatasHarga r={p} />
        <p>{p.scope === "standing" ? "Berlaku terus" : "Untuk pesanan ini"}{Number(p.min_quantity) > 0 && `, paling sedikit ${formatQty(p.min_quantity)} ${p.unit || ""}`}</p>
        {(p.sales_name || p.requested_by_name) && <p>Diajukan {p.sales_name || p.requested_by_name}</p>}
        {p.reason && <p>Alasan: {p.reason}</p>}
        <div className="flex flex-wrap items-center gap-2">Bukti:
          <AttachmentGallery items={buktiHarga(p)} size={64} testId={`mo-harga-bukti-${p.id}`} emptyText="belum dilampirkan" /></div>
      </div>
    );
  }
  if (b.jenis === "special_order" && b.dok) {
    const c = b.dok.custom_item || {};
    return (
      <div className="kn-hp-support grid gap-1">
        <p className="text-kn-text">{c.description || "Tanpa keterangan"}</p>
        <p>{formatQty(c.quantity)} {c.unit}{c.target_price ? `, target ${formatCurrency(c.target_price)}/${c.unit || "satuan"}` : ""}</p>
      </div>
    );
  }
  return (
    <div className="kn-hp-support grid gap-1">
      <p className="text-kn-text">{b.judul}{b.nomor && <>, <NoBreakNumbers text={b.nomor} /></>}</p>
      {b.alasan && <p>{b.alasan}</p>}
      {b.tertahan && <p className="text-kn-warning-text">{b.tertahan}</p>}
    </div>
  );
}

function Baris({ b, terbuka, fokus, sibuk, onBuka, onPutus, onLayar }) {
  const p = awalan(b);
  const dua = b.putus === "harga" || b.putus === "khusus" || b.putus === "tahap";
  return (
    <div data-focus-id={b.id} data-testid={`${p}-${b.id}`} className={`m-card overflow-hidden ${fokus ? "ring-2 ring-kn-action" : ""}`}>
      <button type="button" aria-expanded={terbuka} onClick={onBuka} data-testid={`${p}-buka-${b.id}`}
        className="m-press grid min-h-touch w-full grid-cols-[minmax(0,1fr)_auto] items-center gap-x-3 px-3 py-2.5 text-left">
        <span className="truncate kn-hp-title">{b.judul}</span>
        {b.nilai ? <span className="kn-hp-title tabular-nums">{formatCurrency(b.nilai)}{b.satuan || ""}</span> : <ChevronDown size={18} aria-hidden="true" className={`text-kn-text-2 ${terbuka ? "rotate-180" : ""}`} />}
        <span className="truncate kn-hp-support">{b.ket}</span>
        {b.hari !== null && b.hari !== undefined && <span className={`text-right text-fs-14 ${nadaTunggu(b.hari)}`}>Tunggu {lamaTunggu(b.hari)}</span>}
      </button>
      {terbuka && (
        <div className="grid gap-3 border-t border-kn-divider px-3 py-3" data-testid={`${p}-isi-${b.id}`}>
          <Keterangan b={b} />
          {b.putus && (
            <div className="flex gap-2">
              {dua && <Button className="flex-1" icon={X} disabled={sibuk} testId={`${p}-reject-${b.id}`} onClick={() => onPutus(b, "tidak")}>Tolak</Button>}
              <Button jenis="utama" className="flex-1" icon={Check} sibuk={sibuk} testId={`${p}-approve-${b.id}`} onClick={() => onPutus(b, "ya")}>
                {b.putus === "dokumen" ? "Periksa dan putuskan" : b.putus === "kendala" ? "Putuskan" : b.putus === "langsung" ? b.row.action.label : "Setujui"}</Button>
            </div>
          )}
          {onLayar && <Button jenis={b.putus ? "teks" : "biasa"} icon={ExternalLink} testId={`${p}-open-${b.id}`} onClick={onLayar}>{b.putus ? "Buka dokumennya" : "Buka dan putuskan di layarnya"}</Button>}
        </div>
      )}
    </div>
  );
}

/**
 * `antrean` = hasil `useAntreanHp` · `tahap` = butir lintas tahap yang bisa diputus akun ini · `catatan` = kalimat tentang yang
 * menunggu orang lain · `bukaLayar(b)` → fungsi membuka layarnya, atau `null` bila layarnya tidak termasuk menu akun ini.
 */
export default function MobileApprovalInbox({ user = null, canPrice = true, canSpecial = true, focusId = "", pending = null,
  antrean = null, tahap = [], gagalTahap = "", onUlangTahap, catatan = "", bukaLayar = null }) {
  const own = usePendingApprovals(pending ? { canPrice: false, canSpecial: false } : { canPrice, canSpecial });
  const { prices, specials, errors, reload, loading } = pending || own;
  const [msg, setMsg] = useState(null);
  const [busy, setBusy] = useState("");
  const [jenis, setJenis] = useState("");
  const [q, setQ] = useState("");
  const [terbuka, setTerbuka] = useState(null);   // null = baris pertama terbuka
  const [sampai, setSampai] = useState(0);
  const [jendela, setJendela] = useState(null);
  const ringkas = antrean?.ringkas;
  const cari = q.trim().toLowerCase();
  const penuhi = antrean?.penuhi;
  const batas = sampai || antrean?.SEBARIS || 0;
  useEffect(() => { penuhi?.(jenis, { semua: !!cari, sampai: batas }); }, [penuhi, jenis, cari, batas]);

  // Dari lonceng: jenisnya dipilih dan barisnya terbuka. Harga khusus milik pesanan diputus lewat langkah pesanannya.
  const [fokus, setFokus] = useState("");
  useEffect(() => {
    if (!focusId || loading || antrean?.memuat) return;
    const harga = (prices || []).find((p) => p.id === focusId);
    const lewatPesanan = !!(harga?.so_id && ringkas);
    const id = lewatPesanan ? harga.so_id : focusId;
    setJenis(lewatPesanan ? "sales_order" : harga ? "price" : "special_order"); setQ(""); setTerbuka(id); setFokus(id);
  }, [focusId, loading, !ringkas]);   // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (fokus && terbuka === fokus) document.querySelector(`[data-focus-id="${fokus}"]`)?.scrollIntoView?.({ block: "center" });
  }, [fokus, terbuka, antrean?.isi]);

  const bantu = { prices, specials, tahap: new Map(tahap.map((t) => [t.id, t])), perms: user?.permissions, canPrice, canSpecial };
  const papan = ringkas ? ringkas.items.map((x) => ({ key: x.key, nama: namaAntrean(x.label), jumlah: x.count, sisa: antrean.isi[x.key]?.hidden || 0, gagal: antrean.isi[x.key]?.gagal,
    termuat: !!antrean.isi[x.key], rows: (antrean.isi[x.key]?.rows || []).map((r) => barisPapan(r, x, bantu)) })) : (() => {
    const g = new Map();
    [...(prices || []).map((p) => barisHarga(p)), ...(specials || []).map((s) => barisKhusus(s)), ...tahap.map(barisTahap)].forEach((b) => {
      if (!g.has(b.jenis)) g.set(b.jenis, { key: b.jenis, nama: b.nama, termuat: true, rows: [] });
      g.get(b.jenis).rows.push(b);
    });
    return [...g.values()].map((x) => ({ ...x, jumlah: x.rows.length, sisa: 0 }));
  })();
  const total = ringkas ? ringkas.total : papan.reduce((s, g) => s + g.jumlah, 0);
  const cocok = (b) => !cari || `${b.judul} ${b.ket} ${b.nama} ${b.alasan || ""}`.toLowerCase().includes(cari);
  const tampil = papan.filter((g) => !jenis || g.key === jenis).map((g) => ({ ...g, rows: g.rows.filter(cocok) })).filter((g) => g.rows.length || g.gagal);
  const jumlahTampil = tampil.reduce((s, g) => s + g.rows.length, 0);
  const sisaMuat = papan.filter((g) => (!jenis || g.key === jenis) && !g.termuat).reduce((s, g) => s + g.jumlah, 0);
  const pertama = tampil[0]?.rows[0]?.id;
  const buka = terbuka ?? pertama;
  const memuat = loading || !!antrean?.memuat;
  const belumUtuh = !ringkas && !!antrean?.memuat;

  const selesai = (b, text) => { setMsg({ ok: true, text }); setTerbuka(null); reload(); onUlangTahap?.(); antrean?.segarkan(b?.jenis); };
  async function putuskan(b, cara) {
    if (b.putus === "kendala" && !terhenti(b.row.tugas)) { setJendela({ b }); return; }
    if (b.putus === "dokumen") { setJendela({ b }); return; }
    if (b.putus === "tahap") { setJendela({ b, tahap: { item: b.dok, action: cara === "ya" ? "approve" : "reject" } }); return; }
    setBusy(b.id); setMsg(null);
    try {
      if (b.putus === "kendala") {
        await teruskanTerhenti(b.row.tugas); selesai(b, `${b.nomor || b.judul}: putusan yang terhenti diteruskan.`);
      } else if (b.putus === "langsung") {
        const res = await putuskanBaris(b.row, "mo-putuskan");
        if (res) selesai(b, `${b.nomor || b.judul}: ${res.label.toLowerCase()} tersimpan.`);
      } else {
        // Dialog dibatalkan → null: tanpa pesan galat, tanpa muat ulang.
        const res = await DIALOG[b.putus][cara](b.dok, { defaultNote: "Disetujui dari HP" });
        if (res) selesai(b, res.message);
      }
    } catch (e) { setMsg({ ok: false, text: decisionErrorText(e) }); } finally { setBusy(""); }
  }
  const galat = [...new Set([errors.price, errors.special, gagalTahap, antrean?.gagal].filter(Boolean))];

  return (
    <div className="grid gap-3" data-testid="mo-inbox">
      {/* Selama antrean pertama belum datang jumlahnya belum utuh; angka sebagian tidak ditampilkan sebagai angka akhir. */}
      <p className="kn-hp-support" data-testid="mo-inbox-total">{belumUtuh ? "Menghitung antrean…" : <><b className="text-kn-text tabular-nums">{total}</b> menunggu keputusan</>}</p>
      {papan.length > 1 && (
        <FilterSelect className="!w-full" testId="mo-inbox-jenis" ariaLabel="Jenis persetujuan" value={jenis} onChange={(v) => { setJenis(v || ""); setTerbuka(null); }}
          options={[{ key: "", label: "Semua jenis", count: belumUtuh ? undefined : total }, ...papan.map((g) => ({ key: g.key, label: g.nama, count: g.jumlah }))]} />
      )}
      {total > 5 && <SearchInput value={q} onChange={(v) => { setQ(v); setTerbuka(""); }} placeholder="Cari nama atau nomor" testId="mo-inbox-cari" className="kn-search-touch" />}
      {msg && (msg.ok ? <OkNotice message={msg.text} onDismiss={() => setMsg(null)} testId="mo-inbox-msg" /> : <ErrorNotice message={msg.text} onDismiss={() => setMsg(null)} testId="mo-inbox-msg" />)}
      {galat.map((t) => <ErrorNotice key={t} message={t} testId="mo-inbox-error" onRetry={() => { reload(); onUlangTahap?.(); antrean?.segarkan(); }} />)}
      {tampil.map((g) => (
        <section key={g.key} className="grid gap-2" data-testid={`mo-jenis-${g.key}`}>
          <h2 className="px-1 text-fs-14 font-semibold text-kn-text">{g.nama} <span className="font-normal tabular-nums text-kn-text-2" data-testid={`mo-jenis-jumlah-${g.key}`}>({cari ? g.rows.length : g.jumlah})</span></h2>
          {g.gagal && <ErrorNotice message={g.gagal} onRetry={() => antrean.segarkan(g.key)} />}
          {g.rows.map((b) => (
            <Baris key={b.id} b={b} terbuka={buka === b.id} fokus={fokus === b.id} sibuk={busy === b.id}
              onBuka={() => setTerbuka(buka === b.id ? "" : b.id)} onPutus={putuskan} onLayar={bukaLayar?.(b)} />
          ))}
          {g.sisa > 0 && <p className="px-1 kn-hp-support">{g.sisa} lagi ada di layar kerjanya.</p>}
        </section>
      ))}
      {memuat && <p className="py-3 text-center kn-hp-support" role="status" data-testid="mo-inbox-loading">Memuat antrean…</p>}
      {!memuat && jumlahTampil === 0 && !galat.length && (
        cari ? <EmptyState title={`Tidak ada yang cocok dengan "${q.trim()}".`} actionLabel="Hapus pencarian" onAction={() => setQ("")} testId="mo-inbox-empty" />
          : <EmptyState title="Tidak ada yang menunggu keputusan Anda." text="Semua sudah diputus." testId="mo-inbox-empty" />
      )}
      {!memuat && sisaMuat > 0 && !cari && (
        <Button testId="mo-inbox-lagi" onClick={() => setSampai(jumlahTampil + antrean.SEBARIS)}>Tampilkan lagi ({sisaMuat})</Button>
      )}
      {catatan && <p className="px-1 kn-hp-support" data-testid="mo-queue-note">{catatan}</p>}

      {jendela?.b.putus === "kendala" && (
        <JendelaKendala task={jendela.b.row.tugas} onClose={() => setJendela(null)}
          onSelesai={() => { const { b } = jendela; setJendela(null); selesai(b, `${b.nomor || b.judul}: sudah diputuskan.`); }} />
      )}
      {jendela && !jendela.tahap && jendela.b.putus !== "kendala" && (
        <ApprovalDecisionModal item={jendela.b.dok} currentUser={user} meta={metaDokumen(jendela.b)} onClose={() => setJendela(null)}
          onOpenFull={bukaLayar?.(jendela.b) || undefined} onDecided={(t) => { const { b } = jendela; setJendela(null); selesai(b, t); }} />
      )}
      {jendela?.tahap && (
        <MyApprovalDecisionModal modal={jendela.tahap} requesterText={(v) => actorLabel(v, "")} onClose={() => setJendela(null)}
          onDone={(t) => { const { b } = jendela; setJendela(null); selesai(b, t); }} />
      )}
    </div>
  );
}
