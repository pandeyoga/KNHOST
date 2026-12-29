/**
 * SupplierPrepaymentsPanel (G5-B T11; E7 + VB-4 + O9-3) — **Uang muka ke pemasok** satu pihak: daftar Uang Muka Pemasok
 * (UMP-) + "Beri uang muka" + aksi per baris. Dipasang di rincian Hutang per Pemasok (`APSupplierDetail`), rincian Pemasok
 * Non-produk (`ExpenseVendorsView`), dan Makloon 360 (mitra makloon dibayar di muka, O9-3).
 *
 *  · Daftar: `GET /supplier-prepayments?pihak_id=` (PT dalam cakupan; hanya jenis hutang yang boleh dilihat).
 *  · "Beri uang muka" (izin buat jenis hutang pihak: `supplier_prepayment.create` atau, pemasok non-produk,
 *    `expense_bill.create`): pop-up baku — jenis (jaminan hanya pemasok non-produk), nominal, alasan wajib, rencana
 *    tanggal, catatan → draf di PT aktif. Mode Semua PT: tombol mati + alasan tertulis.
 *  · Aksi baris = daftar `aksi` dari server: Ajukan / Setujui / Tolak (alasan) / Batalkan (alasan) / Ubah / Bayar (rekening,
 *    tanggal) / Catat pengembalian (kas masuk) / Hanguskan (jaminan → akun beban pilihan, alasan). Setiap aksi uang memakai
 *    konfirmasi yang menyebut nominal & PT dokumen (`utils/moneyConfirm`) dan kunci idempoten (`useIntentKey`).
 *  · Uang muka dipotong otomatis saat membayar tagihan berikutnya pihak ini di PT yang sama (form Bayar pemasok); jaminan
 *    tidak pernah dipotong otomatis.
 */
import { useCallback, useEffect, useState } from "react";
import { HandCoins, Plus } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import CashAccountField, { accountCashType, cashAccountBlocked, cashAccountBlockReason, cashAccountLabel }
  from "../../../components/CashAccountField";
import BatalkanUang from "../../../components/BatalkanUang";
import Button from "../../../components/Button";
import EmptyState, { listStateKind } from "../../../components/EmptyState";
import EntityGatedButton from "../../../components/EntityGatedButton";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "../../../components/KNDatePicker";
import KNSelect from "../../../components/KNSelect";
import MoneyInput from "../../../components/MoneyInput";
import OkNotice from "../../../components/OkNotice";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import { useEntityScope } from "../../../context/EntityScopeContext";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal, teksBaku } from "../../../utils/decimalInput";
import { entityShortById } from "../../../utils/entityLabel";
import { formatDate, todayWib } from "../../../utils/formatters";
import { confirmMoney, reasonMoney, rupiahText } from "../../../utils/moneyConfirm";
import { moneyPatch, moneyPost } from "../../../utils/moneyRequest";
import RekeningTujuan from "../payments/RekeningTujuan";
import { Angka } from "../tabelUang";
import { ALASAN_MIN, BIAYA, aksiBaris, bolehUmp, catatanKontrolUmp, cekFormUmp, jenisPilihan, ledgerPihak, nadaStatus,
  umpBody, umpKonfirmasi } from "./supplierPrepaymentShared";

const URL = `${API}/supplier-prepayments`;

function Isian({ label, children, hint = "" }) {
  return (
    <label className="block text-fs-12">
      <span className="mb-1 block font-semibold text-kn-text-2">{label}</span>
      {children}
      {hint && <span className="mt-1 block text-kn-text-2">{hint}</span>}
    </label>
  );
}

/** Pop-up Beri / Ubah uang muka (draf). */
function UmpFormModal({ row, ledger, pihakJenis, pihakId, pihakNama, allPt, onClose, onSaved }) {
  const [meta, setMeta] = useState(null);
  const [jenis, setJenis] = useState(row?.jenis || "uang_muka");
  const [amount, setAmount] = useState(row ? teksBaku(row.amount ?? "") : "");
  const [alasan, setAlasan] = useState(row?.alasan || "");
  const [rencana, setRencana] = useState(row?.rencana_tanggal || "");
  const [notes, setNotes] = useState(row?.notes || "");
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey("ump-form");
  useEffect(() => {
    let hidup = true;
    axios.get(`${URL}/meta`).then((r) => { if (hidup) setMeta(r.data || {}); })
      .catch((e) => { if (hidup) setErr(apiErrorText(e, "Batas persetujuan uang muka belum bisa dimuat.")); });
    return () => { hidup = false; };
  }, []);
  const blok = cekFormUmp({ amount, alasan, jenis, ledger, allPt: !row && allPt,
    tagihanBiayaAktif: meta ? meta.tagihan_biaya_aktif !== false : true });

  async function simpan() {
    if (blok || saving) return;
    const body = umpBody({ pihakJenis, pihakId, jenis, amount, alasan, rencanaTanggal: rencana, notes });
    setSaving(true); setErr("");
    try {
      const r = await intent.send({ id: row?.id || "", ...body }, (k) => (row
        ? moneyPatch(`${URL}/${row.id}`, body, k) : moneyPost(URL, body, k)));
      const d = r.data || {};
      onSaved?.(d, `${d.number || "Uang muka"} ${row ? "diubah" : "dibuat sebagai draf"} — ${rupiahText(d.amount)}. `
        + "Ajukan supaya bisa disetujui dan dibayar.");
    } catch (e) {
      setErr(apiErrorText(e, "Uang muka belum bisa disimpan."));
    } finally { setSaving(false); }
  }

  return (
    <FormModal open onClose={onClose} title={row ? `Ubah ${row.number || "uang muka"}` : "Beri uang muka"} icon={HandCoins}
      subtitle={`${pihakNama || "Pemasok"} · ${ledger === BIAYA ? "Hutang Biaya" : "Hutang Usaha"}`} size="md"
      testId="ump-form" submitTestId="ump-form-submit" onSubmit={simpan} submitLabel={row ? "Simpan" : "Simpan draf"}
      busy={saving} error={err} submitDisabled={Boolean(blok)}>
      <div className="space-y-3">
        <Isian label="Jenis">
          <KNSelect data-testid="ump-form-jenis" aria-label="Jenis uang muka" value={jenis}
            onValueChange={(v) => setJenis(v || "uang_muka")} options={jenisPilihan(ledger)} />
        </Isian>
        <Isian label="Nominal">
          <MoneyInput testId="ump-form-amount" className="field" value={amount} onChange={setAmount} />
        </Isian>
        <Isian label="Alasan" hint={`Wajib, min. ${ALASAN_MIN} huruf — mis. "DP sewa gudang 3 bulan".`}>
          <textarea className="field" data-testid="ump-form-alasan" value={alasan}
            onChange={(e) => setAlasan(e.target.value)} />
        </Isian>
        <div className="grid gap-3 sm:grid-cols-2">
          <Isian label="Rencana tanggal bayar (opsional)">
            <KNDatePicker data-testid="ump-form-rencana" value={rencana} onChange={setRencana} />
          </Isian>
          <Isian label="Catatan (opsional)">
            <input className="field" data-testid="ump-form-notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
          </Isian>
        </div>
        {meta?.kontrol && <p className="text-fs-12 text-kn-text-2" data-testid="ump-form-kontrol">{catatanKontrolUmp(meta.kontrol)}</p>}
        {jenis === "uang_muka" && (
          <p className="text-fs-12 text-kn-text-2">Sesudah dibayar, uang muka dipotong otomatis saat membayar tagihan
            berikutnya {pihakNama || "pemasok ini"} di PT yang sama.</p>
        )}
        {blok && <p className="text-fs-12 text-kn-text-2" data-testid="ump-form-blok">{blok}</p>}
      </div>
    </FormModal>
  );
}

/** Pop-up Bayar / Catat pengembalian / Hanguskan (aksi uang atas UMP yang sudah ada). */
function UmpUangModal({ mode, row, pihakNama, entities, onClose, onDone }) {
  const sisa = Number(row.sisa ?? row.amount ?? 0);
  const [amount, setAmount] = useState(mode === "bayar" ? teksBaku(row.amount ?? "") : teksBaku(sisa || ""));
  const [acc, setAcc] = useState("");
  const [accState, setAccState] = useState("memuat");
  const [accDoc, setAccDoc] = useState(null);
  const [tanggal, setTanggal] = useState(todayWib());
  const [notes, setNotes] = useState("");
  const [akun, setAkun] = useState("");
  const [akunPilihan, setAkunPilihan] = useState([]);
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");
  const intent = useIntentKey(`ump-${mode}`);
  useEffect(() => {
    if (mode !== "hanguskan") return undefined;
    let hidup = true;
    axios.get(`${API}/expense-bills/meta`).then((r) => { if (hidup) setAkunPilihan(r.data?.akun_beban || []); })
      .catch((e) => { if (hidup) setErr(apiErrorText(e, "Daftar akun beban belum bisa dimuat.")); });
    return () => { hidup = false; };
  }, [mode]);

  const nominal = mode === "bayar" ? Number(row.amount || 0) : parseDecimal(amount) || 0;
  const pakaiRekening = mode !== "hanguskan";
  const blok = nominal <= 0 ? "Isi nominal."
    : mode !== "bayar" && Math.round(nominal * 100) > Math.round(sisa * 100) ? `Nominal melebihi sisa ${rupiahText(sisa)}.`
      : pakaiRekening && cashAccountBlocked(accState, acc) ? cashAccountBlockReason(accState) || "Pilih rekening dulu."
        : mode === "hanguskan" && !akun ? "Pilih akun beban."
          : mode === "hanguskan" && notes.trim().length < ALASAN_MIN ? `Tulis alasan (min. ${ALASAN_MIN} huruf).` : "";
  const judul = { bayar: "Bayar uang muka", kembalikan: "Catat pengembalian", hanguskan: "Hanguskan jaminan" }[mode];

  async function kirim() {
    if (blok || saving) return;
    const akunNama = (akunPilihan.find((a) => a.code === akun) || {}).name || "";
    const k = umpKonfirmasi(mode, row, { pihak: pihakNama, nominal,
      rekening: accDoc ? cashAccountLabel(accDoc) : "", akun: akun ? `${akun}${akunNama ? ` ${akunNama}` : ""}` : "" });
    if (!(await confirmMoney({ ...k, entities }))) return;
    const metode = accDoc && accountCashType(accDoc) !== "kas_besar" ? "cash" : "transfer";
    const body = mode === "bayar" ? { account_id: acc, txn_date: tanggal, method: metode, notes: notes.trim() }
      : mode === "kembalikan" ? { amount: nominal, account_id: acc, txn_date: tanggal, notes: notes.trim() }
        : { amount: nominal, akun_beban: akun, alasan: notes.trim(), tanggal };
    const path = { bayar: "pay", kembalikan: "return", hanguskan: "forfeit" }[mode];
    setSaving(true); setErr("");
    try {
      const r = await intent.send({ id: row.id, mode, ...body }, (key) => moneyPost(`${URL}/${row.id}/${path}`, body, key));
      const d = r.data || {};
      const kata = { bayar: "dibayar", kembalikan: "dikembalikan pemasok", hanguskan: "dihanguskan" }[mode];
      onDone?.(d, `${row.number} ${kata} ${rupiahText(nominal)}.${d.warning ? ` ${d.warning}` : ""}`);
    } catch (e) {
      setErr(apiErrorText(e, `${judul} belum berhasil.`));
    } finally { setSaving(false); }
  }

  return (
    <FormModal open onClose={onClose} title={`${judul} ${row.number || ""}`.trim()} icon={HandCoins} size="md"
      subtitle={`${pihakNama || "Pemasok"} · ${entityShortById(entities, row.entity_id, "PT")}`}
      testId={`ump-${mode}-modal`} submitTestId={`ump-${mode}-submit`} onSubmit={kirim}
      submitLabel={{ bayar: "Bayar", kembalikan: "Catat", hanguskan: "Hanguskan" }[mode]} busy={saving} error={err}
      submitDisabled={Boolean(blok)}>
      <div className="space-y-3">
        {mode === "bayar" ? (
          <>
            <p className="notice-bar info text-fs-12" data-testid="ump-pay-amount">Nominal {rupiahText(row.amount)} — sesuai
              uang muka yang disetujui.</p>
            {row.pihak_jenis !== "mitra" && <RekeningTujuan supplierId={row.pihak_id} testId="ump-pay-tujuan" />}
          </>
        ) : (
          <Isian label="Nominal" hint={`Sisa ${row.jenis === "jaminan" ? "jaminan" : "uang muka"}: ${rupiahText(sisa)}.`}>
            <MoneyInput testId={`ump-${mode}-amount`} className="field" value={amount} onChange={setAmount} />
          </Isian>
        )}
        {pakaiRekening && (
          <CashAccountField entityId={row.entity_id} value={acc} onChange={setAcc} onState={setAccState} onAccount={setAccDoc}
            label={mode === "bayar" ? "Dibayar dari rekening" : "Diterima di rekening"} testId={`ump-${mode}-account`} />
        )}
        {mode === "hanguskan" && (
          <Isian label="Akun beban">
            <KNSelect data-testid="ump-hanguskan-akun" aria-label="Akun beban" value={akun} onValueChange={(v) => setAkun(v || "")}
              options={akunPilihan.map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))} searchable />
          </Isian>
        )}
        <Isian label="Tanggal">
          <KNDatePicker data-testid={`ump-${mode}-date`} value={tanggal} onChange={setTanggal} clearable={false} />
        </Isian>
        <Isian label={mode === "hanguskan" ? "Alasan" : "Catatan (opsional)"}>
          <textarea className="field" data-testid={`ump-${mode}-notes`} value={notes}
            onChange={(e) => setNotes(e.target.value)} />
        </Isian>
        {blok && <p className="text-fs-12 text-kn-text-2" data-testid={`ump-${mode}-blok`}>{blok}</p>}
      </div>
    </FormModal>
  );
}

export default function SupplierPrepaymentsPanel({ pihakJenis = "pemasok", pihakId, pihakNama = "", vendorKind = "",
  currentUser, selectedEntity: pilihPt, onChanged, testId = "ump-panel" }) {
  const scope = useEntityScope();
  const selectedEntity = pilihPt ?? scope.selectedEntity;
  const entities = scope.entities;
  const perms = currentUser?.permissions;
  const ledger = ledgerPihak({ pihakJenis, vendorKind });
  const bisaLihat = bolehUmp(perms, ledger, "view");
  const bisaBuat = bolehUmp(perms, ledger, "create");
  const allPt = !selectedEntity || selectedEntity === "all";
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState("");
  const [actErr, setActErr] = useState("");
  const [notice, setNotice] = useState("");
  const [form, setForm] = useState(null);      // {} = baru · baris = ubah
  const [uang, setUang] = useState(null);      // { mode, row }
  const [busy, setBusy] = useState("");
  const intent = useIntentKey("ump-aksi");

  const load = useCallback(async () => {
    if (!bisaLihat || !pihakId) return;
    setLoading(true);
    try {
      const r = await axios.get(URL, { params: { pihak_id: pihakId, page_size: 50 } });
      setData(r.data || { items: [], total: 0 }); setErr("");
    } catch (e) {
      setErr(apiErrorText(e, "Uang muka pemasok ini belum bisa dimuat."));
    } finally { setLoading(false); }
  }, [bisaLihat, pihakId]);
  useEffect(() => { load(); }, [load, selectedEntity]);   // ganti PT di kepala aplikasi → cakupan daftar berubah

  if (!bisaLihat || !pihakId) return null;
  const rows = data?.items || [];
  const keadaan = listStateKind({ loading: loading && !data, error: data ? null : err || null, count: rows.length });

  function selesai(msg) { setNotice(msg); setActErr(""); load(); onChanged?.(); }

  async function kirim(row, aksi, path, body, pesan) {
    setBusy(`${row.id}:${aksi}`); setActErr(""); setNotice("");
    try {
      const r = await intent.send({ id: row.id, aksi, ...body }, (k) => moneyPost(`${URL}/${row.id}/${path}`, body, k));
      selesai(pesan(r.data || {}));
    } catch (e) {
      setActErr(apiErrorText(e, "Aksi uang muka belum berhasil."));
    } finally { setBusy(""); }
  }

  async function jalankan(row, aksi) {
    if (aksi === "ubah") { setForm(row); return; }
    if (["bayar", "kembalikan", "hanguskan"].includes(aksi)) { setUang({ mode: aksi, row }); return; }
    const k = { ...umpKonfirmasi(aksi, row, { pihak: pihakNama }), entities };
    if (aksi === "tolak" || aksi === "batal") {
      const alasan = await reasonMoney(k);
      if (alasan === null) return;
      await kirim(row, aksi, aksi === "tolak" ? "reject" : "cancel", { notes: alasan },
        () => `${row.number} ${aksi === "tolak" ? "ditolak" : "dibatalkan"}.`);
      return;
    }
    if (!(await confirmMoney(k))) return;
    await kirim(row, aksi, aksi === "ajukan" ? "submit" : "approve", {}, (d) => (d.status === "approved"
      ? `${row.number} disetujui — siap dibayar.` : `${row.number} diajukan; menunggu persetujuan.`));
  }

  return (
    <div data-testid={testId}>
      <div className="mb-1.5 flex flex-wrap items-center gap-2">
        <h3 className="flex min-w-0 flex-1 items-center gap-1.5 text-fs-13 font-bold text-kn-text">
          <HandCoins size={14} aria-hidden="true" />{ledger === BIAYA ? "Uang muka & jaminan" : "Uang muka ke pemasok"}
        </h3>
        {bisaBuat && (
          <EntityGatedButton selectedEntity={allPt ? "all" : selectedEntity} what="memberi uang muka"
            className="secondary-button btn-sm whitespace-nowrap" data-testid={`${testId}-create`} onClick={() => setForm({})}>
            <Plus size={13} aria-hidden="true" /> Beri uang muka
          </EntityGatedButton>
        )}
      </div>
      <OkNotice message={notice} onDismiss={() => setNotice("")} testId={`${testId}-notice`} />
      {actErr && <ErrorNotice message={actErr} onDismiss={() => setActErr("")} testId={`${testId}-error`} />}
      {keadaan ? (
        <EmptyState compact kind={keadaan} what="uang muka" error={err || null} onRetry={load}
          title={keadaan === "empty" ? "Belum ada uang muka ke pihak ini." : undefined} testId={`${testId}-state`} />
      ) : (
        <ResponsiveTable testId={`${testId}-table`} rows={rows} rowTestId={(r) => `ump-row-${r.id}`} what="uang muka" columns={[
          { key: "number", header: "Nomor", mobile: "title", render: (r) => <span className="font-semibold">{r.number || "Draf tanpa nomor"}</span> },
          { key: "jenis", header: "Jenis", mobile: "subtitle", lebar: 180, render: (r) => (
            <span className="max-sm:whitespace-normal" title={r.alasan || undefined}>{r.jenis_label}{r.alasan ? ` · ${r.alasan}` : ""}</span>) },
          { key: "pt", header: "PT", priority: 1, render: (r) => entityShortById(entities, r.entity_id, "PT tanpa nama") },
          { key: "status", header: "Status", mobile: "badge", render: (r) => (<>
            <StatusBadge testId={`ump-status-${r.id}`} status={r.status} label={r.status_label} tone={nadaStatus(r)} />
            {r.gl_status === "failed" && <StatusBadge className="ml-1" tone="danger" icon="alert" testId={`ump-gl-failed-${r.id}`} label="Jurnal belum terbit"
              title="Jurnal belum terbit — ulang di Keuangan › Posting Gagal." />}
          </>) },
          { key: "dibayar", header: "Dibayar", render: (r) => (r.status === "paid" && r.pembayaran?.txn_date ? formatDate(r.pembayaran.txn_date) : "–") },
          { key: "amount", header: "Nominal (Rp)", align: "right", render: (r) => <Angka v={r.amount} /> },
          { key: "sisa", header: "Sisa (Rp)", align: "right", mobile: "amount", render: (r) => (
            <span data-testid={`ump-sisa-${r.id}`}>{r.status === "paid" ? <Angka v={r.sisa} tebal /> : "–"}</span>) },
        ]}
          actions={(r) => (aksiBaris(r).length || r.status === "paid" ? <span className="inline-flex flex-wrap items-start justify-end gap-1.5">{aksiBaris(r).map((a) => (
            <Button key={a.key} kecil jenis={a.danger ? "bahaya" : "biasa"} disabled={Boolean(busy)} testId={`ump-act-${a.key}-${r.id}`} onClick={() => jalankan(r, a.key)}>
              {busy === `${r.id}:${a.key}` ? "Memproses…" : a.label}
            </Button>
          ))}
            {(r.pengembalian || []).map((p) => (   /* PP-41 — pengembalian dibatalkan satu per satu, baru pembayarannya */
              <BatalkanUang key={p.id} jenis="kembali_uang_muka" docId={r.id} butir={p.id} biaya={ledger === BIAYA} label={`Batalkan pengembalian ${rupiahText(p.nominal)}`}
                onDone={() => selesai(`Pengembalian ${r.number} dibatalkan.`)} />))}
            {r.status === "paid" && !(r.pengembalian || []).length && (
              <BatalkanUang jenis="bayar_uang_muka" docId={r.id} biaya={ledger === BIAYA} label="Batalkan pembayaran" onDone={() => selesai(`Pembayaran ${r.number} dibatalkan. Uang mukanya kembali menunggu dibayar.`)} />)}
          </span> : null)} />
      )}
      {!keadaan && rows.some((r) => r.gl_status === "failed") && (
        <p className="mt-1 text-fs-13 text-kn-danger-text">Ada jurnal uang muka yang belum terbit — ulang di Keuangan › Posting Gagal.</p>
      )}
      {Number(data?.total || 0) > rows.length && (
        <p className="mt-1 text-fs-12 text-kn-text-2">Menampilkan {rows.length} uang muka terbaru dari {data.total}.</p>
      )}
      {form && (
        <UmpFormModal row={form.id ? form : null} ledger={ledger} pihakJenis={pihakJenis} pihakId={pihakId}
          pihakNama={pihakNama} allPt={allPt} onClose={() => setForm(null)}
          onSaved={(_d, msg) => { setForm(null); selesai(msg); }} />
      )}
      {uang && (
        <UmpUangModal mode={uang.mode} row={uang.row} pihakNama={pihakNama} entities={entities} onClose={() => setUang(null)}
          onDone={(_d, msg) => { setUang(null); selesai(msg); }} />
      )}
    </div>
  );
}
