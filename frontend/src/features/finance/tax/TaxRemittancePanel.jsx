/**
 * TaxRemittancePanel — G1-B (TAX-S, 14-RB-04) · Keuangan › Pajak › PPN & PPh › tab "Setor pajak".
 *
 * Setor PPN, PPh 23, PPh 4(2), dan jenis tambahan (pengaturan `tax.setor_pajak_jenis`) per PT: draf → diposting
 * (kas keluar + jurnal Dr hutang pajak jenis itu / Cr kas-bank, akun dari Pemetaan Akun PT) → batal = jurnal balik.
 * Sumber: GET /api/tax/remittances/outstanding?period · /jenis · GET /api/tax/remittances?masa&jenis&status&page ·
 * POST /api/tax/remittances (draf) · PATCH /{id} · POST /{id}/post · POST /{id}/void · lampiran /{id}/attachments.
 *
 * Wewenang dari izin `tax_remittance.view/create/post/void` (bukan nama peran). Satu PT saja (mode "Semua PT" → tombol
 * buat mati dengan alasan tertulis). Kartu kewajiban per jenis = angka buku besar masa itu (bantuan isi nominal; selisih
 * boleh dan ditampilkan) dan bisa diklik untuk menyaring daftar. Akun hutang yang belum dipetakan ditulis di kartu
 * ("posting akan ditolak") dengan tautan ke Pemetaan Akun. Konfirmasi uang menyebut nominal dan PT (`02` N5); kirim
 * berkunci (`02` N4); rincian = pop-up (pola UI §1 butir 6).
 * G7-L5: kartu per jenis pajak → satu tabel kewajiban (klik baris = saring setorannya); aksi baris = satu tombol + menu.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import { Ban, FileText, Paperclip, Pencil, Plus, Trash2 } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import DetailPopup from "../../../components/DetailPopup";
import EmptyState from "../../../components/EmptyState";
import StatusBadge from "../../../components/StatusBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import FilterSelect from "../../../components/FilterSelect";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNPager from "../../../components/KNPager";
import ListToolbar from "../../../components/ListToolbar";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import RowMenu from "../../../components/RowMenu";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import MediaLightbox from "../../../components/MediaLightbox";
import { AttachmentThumb } from "../../../components/AttachmentThumb";
import CashAccountField, { cashAccountBlocked, cashAccountBlockReason } from "../../../components/CashAccountField";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";
import { formatDate, formatPeriod, todayWib } from "../../../utils/formatters";
import { entityFullById } from "../../../utils/entityLabel";
import { moneyDelete, moneyPatch, moneyPost } from "../../../utils/moneyRequest";
import { confirmMoney, reasonMoney } from "../../../utils/moneyConfirm";
import useIntentKey from "../../../hooks/useIntentKey";
import { canCurrent } from "../../../config/roles";
import { useEntityScope } from "../../../context/EntityScopeContext";
import { useAppNav } from "../../../context/AppNavContext";
import { recentMonths } from "../../hr/payrollUtils";

import { STATUS_OPSI, TEKS_SEMUA_PT, alasanTidakBisaBuat, galatFormSetor, rpSen, statusSetor, teksSelisih } from "./setorPajakUtils";

export { TEKS_SEMUA_PT, TEKS_TANPA_IZIN, alasanTidakBisaBuat, galatFormSetor, rpSen, statusSetor, teksSelisih } from "./setorPajakUtils";
const PAGE_SIZE = 20;
const KET_PPN = "Dari akun hutang PPN di buku besar, jadi PPN masukan di akun lain belum dikurangkan. Kurang bayar menurut faktur ada di tab PPN.";

function LencanaSetor({ doc, testId }) {
  const st = statusSetor(doc);
  return <StatusBadge status={doc.status} tone={st.tone} icon={st.icon} label={st.label} testId={testId} />;
}

/** Kewajiban per jenis pajak menurut buku besar; klik baris menyaring daftar setoran di bawahnya. */
function TabelKewajiban({ items, jenis, onSaring, canMap, onMap }) {
  const siap = (fn) => (it) => (it.akun_siap ? fn(it) : "—");
  const lunas = (it) => Math.abs(Number(it.sisa) || 0) <= 0.005;
  return (
    <ResponsiveTable testId="setor-cards" rows={items} rowKey="jenis" rowTestId={(it) => `setor-card-${it.jenis}`} activeKey={jenis}
      onRowClick={(it) => onSaring(jenis === it.jenis ? "semua" : it.jenis)}
      columns={[
        { key: "nama", header: "Jenis pajak", mobile: "title", render: (it) => <b className="text-kn-action" data-testid={`setor-card-${it.jenis}-saring`}>{it.nama}</b> },
        { key: "kewajiban", header: "Kewajiban (buku besar)", align: "right",
          render: siap((it) => <span data-testid={`setor-card-${it.jenis}-kewajiban`}>{rpSen(it.kewajiban)}</span>) },
        { key: "disetor", header: "Sudah disetor", align: "right", render: siap((it) => <span data-testid={`setor-card-${it.jenis}-disetor`}>{rpSen(it.disetor)}</span>) },
        { key: "sisa", header: "Sisa", align: "right", mobile: "amount",
          render: siap((it) => <b className={lunas(it) ? "text-kn-success-text" : "text-kn-warning-text"} data-testid={`setor-card-${it.jenis}-sisa`}>{rpSen(it.sisa)}</b>) },
        { key: "ket", header: "Keterangan", wrap: true, lebar: 380, mobileWrap: true, render: (it) => {
          if (!it.akun_siap) {
            return (
              <span className="text-kn-warning-text" data-testid={`setor-card-${it.jenis}-belum`}>
                Akun {it.akun_label} belum diatur untuk PT ini — posting setor {it.nama} akan ditolak.
                {canMap && <> <button type="button" className="link-button" data-testid={`setor-card-${it.jenis}-map`}
                  onClick={(e) => { e.stopPropagation(); onMap(); }}>Atur di Pemetaan Akun</button></>}
              </span>
            );
          }
          // putaran 1 — I-1/I-2: akun terpetakan tetapi posting akan ditolak
          if (it.akun_masalah) return <span className="text-kn-warning-text" data-testid={`setor-card-${it.jenis}-masalah`}>{it.akun_masalah}</span>;
          // SSOT-12 — cara menghitung setoran PPN belum diputuskan pemilik; layar menyebut dari mana angkanya.
          const asal = it.jenis === "ppn" ? KET_PPN : "";
          const bersama = it.akun_bersama ? `Akun ${it.akun_kode} dipakai bersama jenis lain: sisa sudah dikurangi semua setorannya.` : "";
          return asal || bersama ? <span data-testid={`setor-card-${it.jenis}-ket`}>{[asal, bersama].filter(Boolean).join(" ")}</span> : null;
        } },
      ]} />
  );
}

function Baris({ label, children, testId }) {
  return (
    <div className="grid grid-cols-[150px_1fr] gap-2 py-1 text-fs-13" data-testid={testId}>
      <dt className="text-kn-text-2">{label}</dt><dd className="min-w-0 break-words text-kn-text">{children}</dd>
    </div>
  );
}

/** Rincian setor pajak (pop-up): isi dokumen, kas & jurnal, potret kewajiban saat posting, NTPN, lampiran. */
function RincianSetor({ doc, pt, canCreate, onClose, onChanged }) {
  const [ntpn, setNtpn] = useState(doc.ntpn || "");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const [lihat, setLihat] = useState(-1);
  const fileRef = useRef(null);
  const atts = doc.attachments || [];
  const attItems = atts.map((a) => ({ url: `${API}/tax/remittances/${doc.id}/attachments/${a.id}`, filename: a.filename, content_type: a.content_type }));
  const bolehNtpn = canCreate && ["draf", "diposting"].includes(doc.status);
  const potret = doc.potret_kewajiban || null;

  const muatUlang = async () => {
    try { onChanged((await axios.get(`${API}/tax/remittances/${doc.id}`)).data); } catch (e) { setErr(apiErrorText(e, "Rincian gagal dimuat ulang.")); }
  };
  const simpanNtpn = async () => {
    setBusy(true); setErr("");
    try { await moneyPatch(`${API}/tax/remittances/${doc.id}`, { ntpn }, ""); await muatUlang(); }
    catch (e) { setErr(apiErrorText(e, "Nomor bukti setor gagal disimpan.")); } finally { setBusy(false); }
  };
  const unggah = async (file) => {
    if (!file) return;
    setBusy(true); setErr("");
    try {
      const fd = new FormData();
      fd.append("file", file);
      // Lampiran bukan aksi uang: tanpa Idempotency-Key (isi multipart berbeda tiap unggah).
      await moneyPost(`${API}/tax/remittances/${doc.id}/attachments`, fd, "");
      await muatUlang();
    } catch (e) { setErr(apiErrorText(e, "Lampiran gagal diunggah.")); } finally { setBusy(false); if (fileRef.current) fileRef.current.value = ""; }
  };
  const hapus = async (a) => {
    const ok = await askConfirm({ title: `Hapus lampiran ${a.filename}?`, message: "Berkas bukti ini dihapus dari draf setor pajak.",
      danger: true, confirmLabel: "Hapus Lampiran", testId: "setor-att-delete-confirm" });
    if (!ok) return;
    setBusy(true); setErr("");
    try { await moneyDelete(`${API}/tax/remittances/${doc.id}/attachments/${a.id}`, ""); await muatUlang(); }
    catch (e) { setErr(apiErrorText(e, "Lampiran gagal dihapus.")); } finally { setBusy(false); }
  };

  return (
    <DetailPopup open onClose={onClose} maxWidth="max-w-2xl" title={doc.number} subtitle="Setor pajak" testId="setor-detail"
      badges={<LencanaSetor doc={doc} testId="setor-detail-status" />}>
      <ErrorNotice message={err} onDismiss={() => setErr("")} testId="setor-detail-error" />
      <dl className="divide-y divide-kn-divider">
        <Baris label="PT">{pt}</Baris>
        <Baris label="Jenis · masa">{doc.jenis_nama || doc.jenis} · {formatPeriod(doc.masa)}</Baris>
        <Baris label="Nominal" testId="setor-detail-nominal"><span className="font-semibold tabular-nums">{rpSen(doc.nominal)}</span></Baris>
        <Baris label="Tanggal setor">{formatDate(doc.tanggal_setor)} <span className="text-fs-12 text-kn-text-2">(tanggal jurnal)</span></Baris>
        <Baris label="Rekening sumber">{doc.account_name || "—"}</Baris>
        {doc.contra_account_code && <Baris label="Akun hutang">{doc.contra_account_code}</Baris>}
        {doc.cash_txn_number && <Baris label="Kas keluar">{doc.cash_txn_number}</Baris>}
        {doc.journal_entry_number && <Baris label="Jurnal" testId="setor-detail-jurnal">{doc.journal_entry_number}</Baris>}
        {doc.void_journal_number && <Baris label="Jurnal pembalik">{doc.void_journal_number}</Baris>}
        {doc.gl_status === "failed" && <Baris label="Jurnal">Gagal: {doc.gl_error || "—"}. Ulangi dari Keuangan › Posting Gagal atau tombol Posting.</Baris>}
        {potret && potret.sisa != null && (
          <Baris label="Saat posting" testId="setor-detail-potret">Sisa kewajiban {rpSen(potret.sisa)} · selisih {rpSen(potret.selisih)}</Baris>
        )}
        {doc.void_reason && <Baris label="Alasan batal">{doc.void_reason}</Baris>}
        {doc.catatan && <Baris label="Catatan">{doc.catatan}</Baris>}
        <Baris label="Nomor bukti setor">
          {bolehNtpn ? (
            <div className="flex flex-wrap items-center gap-2">
              <input className="field w-56" data-testid="setor-detail-ntpn" value={ntpn} maxLength={40} placeholder="NTPN / nomor bukti bank"
                onChange={(e) => setNtpn(e.target.value)} />
              <button type="button" className="secondary-button btn-sm" data-testid="setor-detail-ntpn-save"
                disabled={busy || ntpn === (doc.ntpn || "")} onClick={simpanNtpn}>Simpan</button>
            </div>
          ) : (doc.ntpn || "—")}
        </Baris>
      </dl>
      <div className="mt-3">
        <div className="mb-1 flex items-center justify-between gap-2">
          <h4 className="flex items-center gap-1.5 text-fs-13 font-semibold text-kn-text"><Paperclip size={13} aria-hidden="true" />Lampiran bukti setor</h4>
          {bolehNtpn && (
            <label className="secondary-button btn-sm cursor-pointer" data-testid="setor-att-add">
              Tambah lampiran
              <input ref={fileRef} type="file" className="hidden" accept="image/*,application/pdf" disabled={busy}
                data-testid="setor-att-input" onChange={(e) => unggah(e.target.files?.[0])} />
            </label>
          )}
        </div>
        {atts.length === 0 ? <EmptyState kind="empty" compact what="lampiran" title="Belum ada lampiran (opsional)." testId="setor-att-empty" /> : (
          <ul className="space-y-1.5">
            {atts.map((a, i) => (
              <li key={a.id} className="flex items-center gap-2" data-testid={`setor-att-${a.id}`}>
                <AttachmentThumb size={32} item={attItems[i]} onOpen={() => setLihat(i)} testId={`setor-att-thumb-${a.id}`} />
                <span className="min-w-0 flex-1 truncate text-fs-13">{a.filename}<span className="block text-fs-12 text-kn-text-2">{a.uploaded_by || "—"} · {formatDate(a.uploaded_at)}</span></span>
                {canCreate && doc.status === "draf" && (
                  <button type="button" className="icon-button" aria-label={`Hapus ${a.filename}`} data-testid={`setor-att-del-${a.id}`}
                    disabled={busy} onClick={() => hapus(a)}><Trash2 size={14} /></button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
      {lihat >= 0 && <MediaLightbox items={attItems} index={lihat} onClose={() => setLihat(-1)} testId="setor-att-lightbox" />}
    </DetailPopup>
  );
}

export default function TaxRemittancePanel({ period }) {
  const { canWrite, selectedEntity, entities } = useEntityScope();
  const canCreate = canCurrent("tax_remittance", "create");
  const canPost = canCurrent("tax_remittance", "post");
  const canVoid = canCurrent("tax_remittance", "void");
  const { canOpen, go } = useAppNav() || {};
  const pt = entityFullById(entities, selectedEntity, "PT ini");
  const masa = period || recentMonths(2)[1];
  const [kew, setKew] = useState(null);
  const [kewState, setKewState] = useState("loading");
  const [kewErr, setKewErr] = useState("");
  const [jenisList, setJenisList] = useState([]);
  const [jenisGagal, setJenisGagal] = useState(false);
  const [list, setList] = useState({ items: [], total: 0 });
  const [listState, setListState] = useState("loading");
  const [listErr, setListErr] = useState("");
  const [jenis, setJenis] = useState("semua");
  const [status, setStatus] = useState("semua");
  const [page, setPage] = useState(1);
  const [form, setForm] = useState(null);   // null = tertutup; {id?, …isian}
  const [acc, setAcc] = useState("");
  const [accState, setAccState] = useState("");
  const [busy, setBusy] = useState(false);
  const [formErr, setFormErr] = useState("");
  const [aksiErr, setAksiErr] = useState("");
  const [msg, setMsg] = useState("");
  const [detail, setDetail] = useState(null);
  const intentBuat = useIntentKey("setor-pajak");
  const intentPost = useIntentKey("setor-pajak-post");
  const intentBatal = useIntentKey("setor-pajak-batal");

  const loadKew = useCallback(async () => {
    if (!canWrite) { setKew(null); setKewState("ready"); return; }
    setKewState("loading");
    try {
      const r = await axios.get(`${API}/tax/remittances/outstanding`, { params: { period: masa } });
      setKew(r.data || null); setKewErr(""); setKewState("ready");
    } catch (e) { setKewErr(apiErrorText(e) || ""); setKewState("error"); }
  }, [canWrite, masa]);
  const loadJenis = useCallback(async () => {
    try { setJenisList((await axios.get(`${API}/tax/remittances/jenis`)).data?.items || []); setJenisGagal(false); }
    catch { setJenisGagal(true); }   // galat tidak ditelan jadi "belum ada jenis": alasan tombol buat menyebutnya
  }, []);
  const loadList = useCallback(async () => {
    setListState("loading");
    try {
      const r = await axios.get(`${API}/tax/remittances`, { params: { masa, page, page_size: PAGE_SIZE,
        jenis: jenis === "semua" ? undefined : jenis, status: status === "semua" ? undefined : status } });
      setList(r.data || { items: [], total: 0 }); setListErr(""); setListState("ready");
    } catch (e) { setListErr(apiErrorText(e) || ""); setListState("error"); }
  }, [masa, page, jenis, status]);
  useEffect(() => { loadKew(); }, [loadKew, selectedEntity]);
  useEffect(() => { loadJenis(); }, [loadJenis, selectedEntity]);
  useEffect(() => { loadList(); }, [loadList, selectedEntity]);
  const muatSemua = () => Promise.all([loadKew(), loadList()]);

  const kewOf = (k) => (kew?.items || []).find((it) => it.jenis === k) || null;
  const alasan = alasanTidakBisaBuat({ canWrite, canCreate, jenisCount: canWrite ? jenisList.length : null, jenisGagal });
  const monthOpts = Array.from(new Set([masa, ...recentMonths(13)])).map((m) => ({ value: m, label: formatPeriod(m) }));
  const jenisOpts = [{ key: "semua", label: "Semua jenis" }, ...jenisList.map((j) => ({ key: j.kode, label: j.nama }))];
  const ubah = (patch) => setForm((f) => ({ ...f, ...patch }));
  const sisaForm = form && form.masa === masa ? kewOf(form.jenis)?.sisa ?? null : null;

  const buka = (d = null) => {
    if (d) {
      setForm({ id: d.id, jenis: d.jenis, masa: d.masa, nominal: teksBaku(d.nominal ?? ""), tanggal_setor: d.tanggal_setor,
        cash_type: d.cash_type || "kas_besar", ntpn: d.ntpn || "", catatan: d.catatan || "" });
      setAcc(d.account_id || "");
    } else {
      const k = jenis !== "semua" ? jenis : (jenisList[0]?.kode || "");
      const s = kewOf(k)?.sisa;
      setForm({ jenis: k, masa, nominal: s > 0 ? String(s) : "", tanggal_setor: todayWib(), cash_type: "kas_besar", ntpn: "", catatan: "" });
      setAcc("");
    }
    setFormErr("");
  };

  const simpan = async () => {
    const g = galatFormSetor(form);
    if (g) { setFormErr(g); return; }
    const body = { jenis: form.jenis, masa: form.masa, nominal: parseDecimal(form.nominal), tanggal_setor: form.tanggal_setor,
      account_id: acc || "", cash_type: form.cash_type, ntpn: form.ntpn || "", catatan: form.catatan || "" };
    setBusy(true);
    try {
      const r = form.id ? await moneyPatch(`${API}/tax/remittances/${form.id}`, body, "")
        : await intentBuat.send(body, (k) => moneyPost(`${API}/tax/remittances`, body, k));
      setForm(null);
      setMsg(`Draf ${r.data?.number || ""} tersimpan. Posting untuk mencatat kas keluar dan jurnalnya.`);
      await loadList();
    } catch (e) { setFormErr(apiErrorText(e) || "Draf setor pajak gagal disimpan."); } finally { setBusy(false); }
  };

  const posting = async (d) => {
    const k = kewOf(d.jenis);
    const sel = d.masa === masa ? teksSelisih(d.nominal, k?.sisa) : "";
    const ok = await confirmMoney({
      title: `Posting setor ${d.jenis_nama || d.jenis} ${d.number}?`,
      effect: `Setor ${d.jenis_nama || d.jenis} masa ${formatPeriod(d.masa)} dari rekening ${d.account_name || "terpilih"}, `
        + `bertanggal ${formatDate(d.tanggal_setor)}. Kas keluar dan jurnal (hutang pajak berkurang, kas berkurang) dibuat.`
        + (sel ? ` ${sel}` : ""),
      amount: d.nominal, entityId: d.entity_id || selectedEntity, entities, confirmLabel: "Posting setor pajak",
      testId: "setor-post-confirm",
    });
    if (!ok) return;
    setBusy(true); setAksiErr("");
    try {
      const r = await intentPost.send({ id: d.id }, (key) => moneyPost(`${API}/tax/remittances/${d.id}/post`, {}, key));
      setMsg(`Setor pajak ${r.data?.number || d.number} diposting: jurnal ${r.data?.journal_entry_number || ""}.${r.data?.peringatan ? ` ${r.data.peringatan}` : ""}`);
      await muatSemua();
    } catch (e) { setMsg(""); setAksiErr(apiErrorText(e) || "Setor pajak gagal diposting."); await muatSemua(); }
    finally { setBusy(false); }
  };

  const batalkan = async (d) => {
    const draf = d.status === "draf";
    const reason = await reasonMoney({
      title: `Batalkan setor pajak ${d.number}?`,
      effect: draf ? `Draf setor ${d.jenis_nama || d.jenis} masa ${formatPeriod(d.masa)} dibatalkan (belum ada kas dan jurnal).`
        : `Kas setoran dibatalkan dan jurnalnya dibalik bertanggal ${formatDate(d.tanggal_setor)}; hutang `
          + `${d.jenis_nama || d.jenis} masa ${formatPeriod(d.masa)} kembali menjadi sisa kewajiban.`,
      amount: d.nominal, entityId: d.entity_id || selectedEntity, entities, confirmLabel: "Batalkan setor pajak",
      danger: true, testId: "setor-void-confirm", reasonLabel: "Alasan pembatalan",
    });
    if (!reason) return;
    setBusy(true); setAksiErr("");
    try {
      const body = { reason };
      await intentBatal.send({ id: d.id, ...body }, (key) => moneyPost(`${API}/tax/remittances/${d.id}/void`, body, key));
      setMsg(`Setor pajak ${d.number} dibatalkan${draf ? "" : "; jurnalnya dibalik"}.`);
      await muatSemua();
    } catch (e) { setMsg(""); setAksiErr(apiErrorText(e) || "Setor pajak gagal dibatalkan."); await muatSemua(); }
    finally { setBusy(false); }
  };

  const rows = list.items || [];
  const blokRekening = cashAccountBlocked(accState, acc);
  const keItems = kew?.items || [];

  return (
    <div className="space-y-3" data-testid="setor-panel">
      <OkNotice message={msg} onDismiss={() => setMsg("")} testId="setor-msg" />
      {!canWrite ? (
        <EmptyState testId="setor-all-pt" title="Pilih satu PT dulu." text={`Kewajiban dan setor pajak dihitung per PT. ${TEKS_SEMUA_PT} di pemilih PT (kanan atas) untuk melihatnya.`} />
      ) : kewState === "loading" ? (
        <EmptyState kind="loading" compact what="kewajiban" testId="setor-kew-loading" />
      ) : kewState === "error" ? (
        <ErrorNotice testId="setor-kew-error" message={`Kewajiban tidak bisa dimuat. ${kewErr}`.trim()} onRetry={loadKew} />
      ) : (
        <TabelKewajiban items={keItems} jenis={jenis} canMap={!!canOpen?.("gl-account-mappings")}
          onMap={() => go?.("gl-account-mappings")} onSaring={(k) => { setJenis(k); setPage(1); }} />
      )}

      <section>
        <ListToolbar testId="setor-bilah" count={<span data-testid="setor-count">{list.total || 0} setoran</span>}
          actions={(
            <>
              {alasan && <span className="text-fs-12 text-kn-text-2" data-testid="setor-create-why">{alasan}</span>}
              <Button jenis="utama" icon={Plus} testId="setor-create" disabled={!!alasan || busy} onClick={() => buka()}>Buat setor pajak</Button>
            </>
          )}>
          <h3 className="text-fs-14 font-bold">Setor pajak {formatPeriod(masa)}</h3>
          <FilterSelect testId="setor-filter-jenis" value={jenis} ariaLabel="Jenis setor pajak" onChange={(k) => { setJenis(k || "semua"); setPage(1); }} options={jenisOpts} />
          <FilterSelect testId="setor-filter-status" value={status} ariaLabel="Status setor pajak" onChange={(k) => { setStatus(k || "semua"); setPage(1); }} options={STATUS_OPSI} />
        </ListToolbar>
        <ErrorNotice testId="setor-aksi-error" message={aksiErr} onDismiss={() => setAksiErr("")} />
        <ResponsiveTable testId="setor-table" rows={rows} loading={listState === "loading"} what="setor pajak"
          error={listState === "error" ? `Setor pajak tidak bisa dimuat. ${listErr}`.trim() : ""} onRetry={loadList}
          filtered={jenis !== "semua" || status !== "semua"} onReset={() => { setJenis("semua"); setStatus("semua"); setPage(1); }}
          rowTestId={(d) => `setor-row-${d.id}`} onRowClick={setDetail} activeKey={detail?.id}
          empty={<EmptyState testId="setor-list-empty" title="Belum ada setor pajak untuk masa ini." text="Setoran dicatat sebagai draf dulu, lalu diposting." />}
          columns={[
            { key: "number", header: "Nomor", mobile: "subtitle", render: (d) => <b className="text-kn-action" data-testid={`setor-open-${d.id}`}>{d.number}</b> },
            { key: "jenis", header: "Jenis", mobile: "title", render: (d) => d.jenis_nama || d.jenis },
            { key: "tanggal_setor", header: "Tanggal setor", render: (d) => formatDate(d.tanggal_setor) },
            { key: "ntpn", header: "Nomor bukti", render: (d) => d.ntpn || "—" },
            { key: "nominal", header: "Nominal", align: "right", mobile: "amount", render: (d) => <b>{rpSen(d.nominal)}</b> },
            { key: "status", header: "Status", mobile: "badge", render: (d) => <LencanaSetor doc={d} testId={`setor-row-status-${d.id}`} /> },
          ]}
          actions={!canWrite ? undefined : (d) => {
            const bisaUbah = canCreate && d.status === "draf";
            const bisaPost = canPost && (d.status === "draf" || d.status === "memposting");
            const bisaBatal = canVoid && (d.status === "draf" || d.status === "diposting");
            return (
              <>
                {bisaPost && <Button kecil disabled={busy} onClick={() => posting(d)} testId={`setor-post-${d.id}`}>Posting</Button>}
                <RowMenu label={`Aksi lain ${d.number}`} testId={`setor-menu-${d.id}`} items={[
                  bisaUbah && { key: "ubah", label: "Ubah draf", icon: Pencil, disabled: busy, onClick: () => buka(d), testId: `setor-edit-${d.id}` },
                  bisaBatal && { key: "batal", label: "Batalkan", icon: Ban, bahaya: true, disabled: busy, onClick: () => batalkan(d), testId: `setor-void-${d.id}` },
                ]} />
              </>
            );
          }}
          footer={<KNPager page={page} pageSize={PAGE_SIZE} total={list.total || 0} onChange={setPage} testId="setor-pager" />} />
      </section>

      <FormModal open={!!form} onClose={() => setForm(null)} title={form?.id ? "Ubah draf setor pajak" : "Buat setor pajak"}
        subtitle={pt} icon={FileText} testId="setor-form" onSubmit={simpan} submitLabel="Simpan draf" busy={busy}
        submitDisabled={blokRekening} error={formErr}>
        {form && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div><label className="field-label">Jenis <span className="req">*</span></label>
              <KNSelect data-testid="setor-form-jenis" value={form.jenis} className="field" onValueChange={(v) => ubah({ jenis: v })}
                options={jenisList.map((j) => ({ value: j.kode, label: j.nama }))} /></div>
            <div><label className="field-label">Masa pajak <span className="req">*</span></label>
              <KNSelect data-testid="setor-form-masa" value={form.masa} className="field" onValueChange={(v) => ubah({ masa: v })} options={monthOpts} /></div>
            <div><label className="field-label">Nominal (Rp) <span className="req">*</span></label>
              <MoneyInput testId="setor-form-nominal" className="field" value={form.nominal || ""} onChange={(v) => ubah({ nominal: v })} />
              {sisaForm != null && (
                <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="setor-form-sisa">Sisa kewajiban (buku besar): {rpSen(sisaForm)}
                  {teksSelisih(parseDecimal(form.nominal), sisaForm) && <span className="block text-kn-warning-text" data-testid="setor-form-selisih">{teksSelisih(parseDecimal(form.nominal), sisaForm)} Boleh, tetap bisa diposting.</span>}</p>
              )}</div>
            <div><label className="field-label">Tanggal setor <span className="req">*</span></label>
              <KNDatePicker data-testid="setor-form-tanggal" value={form.tanggal_setor || ""} onChange={(v) => ubah({ tanggal_setor: v })} clearable={false} />
              <p className="mt-1 text-fs-12 text-kn-text-2">Tanggal ini menjadi tanggal jurnal.</p></div>
            <div className="sm:col-span-2">
              <CashAccountField entityId={selectedEntity} cashType={form.cash_type} value={acc} onChange={setAcc} onState={setAccState} testId="setor-form-rekening" />
              {blokRekening && <p className="mt-1 text-fs-12 text-kn-danger-text" data-testid="setor-form-rekening-why">{cashAccountBlockReason(accState)}</p>}</div>
            <div><label className="field-label">Nomor bukti setor (NTPN)</label>
              <input data-testid="setor-form-ntpn" className="field" value={form.ntpn || ""} maxLength={40} onChange={(e) => ubah({ ntpn: e.target.value })} placeholder="Boleh diisi nanti" /></div>
            <div><label className="field-label">Catatan</label>
              <input data-testid="setor-form-catatan" className="field" value={form.catatan || ""} onChange={(e) => ubah({ catatan: e.target.value })} /></div>
          </div>
        )}
      </FormModal>

      {detail && (
        <RincianSetor doc={detail} pt={pt} canCreate={canCreate && canWrite} onClose={() => setDetail(null)}
          onChanged={(d) => { setDetail(d); loadList(); }} />
      )}
    </div>
  );
}
