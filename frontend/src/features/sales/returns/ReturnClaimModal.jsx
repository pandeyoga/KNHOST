/** RQC-T13 — satu klaim pemasok/makloon (KRP-): Periksa (ubah harga baris & ongkir) → Teruskan (Buat retur beli / Tandai
 *  diteruskan manual + rujukan) · Batalkan (alasan). Tulis butuh `sales_return.post` (retur beli juga `purchase_return.create`).
 *  "Teruskan" baru aktif sesudah "Periksa" (status `diperiksa`); klaim makloon / pihak belum diketahui hanya "diteruskan manual"
 *  (spec §5.5(7), §12 `KLAIM_SUDAH_DIPUTUS`). Galat server tampil lewat `apiErrorText`. */
import { useEffect, useRef, useState } from "react";
import { ClipboardCheck } from "lucide-react";
import axios, { API } from "../../../services/apiClient";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import ResponsiveTable from "../../../components/ResponsiveTable";
import StatusBadge from "../../../components/StatusBadge";
import MoneyInput from "../../../components/MoneyInput";
import { can } from "../../../config/roles";
import useIntentKey from "../../../hooks/useIntentKey";
import { moneyPost } from "../../../utils/moneyRequest";
import { apiErrorText } from "../../../utils/apiError";
import { askConfirm, askReason } from "../../../services/confirmService";
import { formatCurrency, formatQty, isMasked } from "../../../utils/formatters";
import { angkaKirim } from "../../../utils/isianTertutup";
import { CLAIM_PARTY_LABEL, CLAIM_STATUS_LABEL } from "./qc2Labels";

const BASIS = { harga_po: "Harga PO", nilai_buku: "Nilai buku" };
const MIN_RUJUKAN = 3;
const NADA = { draf: "neutral", diperiksa: "info", diteruskan: "success", dibatalkan: "danger" };

export default function ReturnClaimModal({ open, claimId, currentUser, onClose, onChanged, onOpenReturn }) {
  const perms = currentUser?.permissions;
  const canPost = can(perms, "sales_return", "post");
  const canBuy = can(perms, "purchase_return", "create");
  const [k, setK] = useState(null);
  const [prices, setPrices] = useState({});
  const [ongkir, setOngkir] = useState("");
  const [mode, setMode] = useState("");
  const [reference, setReference] = useState("");
  const [warehouse, setWarehouse] = useState("");
  const [warehouses, setWarehouses] = useState([]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const lock = useRef(false);
  const intent = useIntentKey("klaim");

  const terapkan = (doc) => {
    setK(doc);
    setPrices(Object.fromEntries((doc.lines || []).map((l) => [l.roll_id, l.unit_price ?? ""])));
    setOngkir(doc.ongkir_amount ?? "");
  };
  useEffect(() => {
    setErr(""); setK(null); setReference(""); setMode("");
    if (!open || !claimId) return;
    axios.get(`${API}/sales-returns-claims/${claimId}`).then((r) => terapkan(r.data)).catch((e) => setErr(apiErrorText(e)));
  }, [open, claimId]);
  const perluGudang = open && canPost;
  useEffect(() => {
    if (!perluGudang) return;
    axios.get(`${API}/warehouses`).then((r) => setWarehouses(Array.isArray(r.data) ? r.data : r.data?.items || []))
      .catch((e) => setErr(apiErrorText(e)));
  }, [perluGudang]);

  async function aksi(kind, body, pre) {
    if (lock.current) return;
    lock.current = true; setBusy(true); setErr("");
    try {
      if (pre && !(await pre())) return;
      const res = await intent.send({ kind, claim: k.id, body }, (key) => moneyPost(`${API}/sales-returns-claims/${k.id}/${kind}`, body, key));
      terapkan(res.data); onChanged?.(res.data);
    } catch (e) { setErr(apiErrorText(e)); } finally { lock.current = false; setBusy(false); }
  }
  const periksa = () => aksi("check", { lines: (k.lines || []).map((l) => ({ roll_id: l.roll_id, unit_price: angkaKirim(prices[l.roll_id]) })),
    ...(ongkir !== "" ? { ongkir_amount: angkaKirim(ongkir) } : {}), note: "" });
  const modeAktif = (doc) => (doc?.party_type === "pemasok" && !!doc?.party_id && canBuy ? (mode || "retur_beli") : "manual");
  const teruskan = () => aksi("forward", { mode: modeAktif(k), reference: reference.trim(), warehouse_id: modeAktif(k) === "retur_beli" ? warehouse : "" },
    () => askConfirm({ title: modeAktif(k) === "retur_beli" ? `Buat retur beli untuk klaim ${k.number}?` : `Tandai klaim ${k.number} diteruskan manual?`,
      description: modeAktif(k) === "retur_beli" ? "Roll cacat dikembalikan ke pemasok lewat retur beli (nota debit)." : `Rujukan: ${reference.trim()}`, confirmLabel: "Teruskan" }));
  const batal = async () => {
    const alasan = await askReason({ title: `Batalkan klaim ${k.number}?`, danger: true, reasonLabel: "Alasan pembatalan", confirmLabel: "Batalkan klaim" });
    if (alasan !== null) aksi("cancel", { reason: alasan });
  };

  const money = k && k.total !== undefined;
  const open_ = k && ["draf", "diperiksa"].includes(k.status);
  const edit = open_ && canPost && money;
  const bisaBeli = k?.party_type === "pemasok" && !!k?.party_id && canBuy;
  const opsiMode = bisaBeli ? [{ value: "retur_beli", label: "Buat retur beli" }, { value: "manual", label: "Tandai diteruskan manual" }] : [{ value: "manual", label: "Tandai diteruskan manual" }];
  const effMode = bisaBeli ? (mode || "retur_beli") : "manual";
  const rujukanOk = effMode === "retur_beli" || reference.trim().length >= MIN_RUJUKAN;
  const KOLOM = [
    { key: "roll", header: "Roll", mobile: "title", render: (l) => <b>{l.roll_no}</b> },
    { key: "qty", header: "Jumlah", align: "right", render: (l) => `${formatQty(l.qty)} ${l.unit}` },
    ...(money ? [
      { key: "basis", header: "Dasar harga", render: (l) => BASIS[l.basis] || l.basis || "—" },
      { key: "harga", header: "Harga satuan", align: "right", render: (l) => (edit && !isMasked(l.unit_price)
        ? <MoneyInput className="field w-32 text-right tabular-nums" aria-label={`Harga satuan ${l.roll_no}`} testId={`krp-price-${l.roll_no}`} showPreview={false} value={prices[l.roll_id] ?? ""} onChange={(v) => setPrices({ ...prices, [l.roll_id]: v })} />
        : formatCurrency(l.unit_price)) },
      { key: "jumlah", header: "Nilai", align: "right", mobile: "amount", render: (l) => formatCurrency(l.amount) },
    ] : []),
  ];
  return (
    <FormModal open={open} onClose={onClose} size="lg" icon={ClipboardCheck} testId="krp-modal"
      title={k ? `Klaim ${k.number}` : "Klaim pemasok"}
      subtitle={k ? `${[CLAIM_PARTY_LABEL[k.party_type], k.party_name].filter(Boolean).join(" ")}, retur ${k.return_number}` : ""}
      footer={open_ && canPost ? (
        <div className="kn-modal-actions">
          <Button disabled={busy} testId="krp-cancel" onClick={batal}>Batalkan klaim</Button>
          <Button disabled={busy} testId="krp-check" onClick={periksa}>Periksa</Button>
          <Button jenis="utama" testId="krp-forward-go" disabled={busy || k.status !== "diperiksa" || !rujukanOk} title={k.status !== "diperiksa" ? "Periksa klaim dulu sebelum diteruskan." : ""} onClick={teruskan}>
            {effMode === "retur_beli" ? "Buat retur beli" : "Tandai diteruskan manual"}</Button>
        </div>
      ) : undefined}>
      <ErrorNotice message={err} testId="krp-error" />
      {!k && !err && <p className="text-fs-13 text-kn-text-2">Memuat klaim…</p>}
      {k && (
        <div className="space-y-4 text-fs-13" data-testid="krp-detail">
          <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
            <StatusBadge testId="krp-status" status={k.status} tone={NADA[k.status] || "neutral"} label={CLAIM_STATUS_LABEL[k.status] || k.status} />
            {money && <b data-testid="krp-total">Total {formatCurrency(k.total)}</b>}
            {onOpenReturn && <Button jenis="teks" kecil testId="krp-open-return" onClick={() => { onClose?.(); onOpenReturn(k.return_id, k.return_number); }}>Buka retur {k.return_number}</Button>}
          </div>
          <ResponsiveTable testId="krp-lines" columns={KOLOM} rows={k.lines || []} rowKey="roll_id" rowTestId={(l) => `krp-line-${l.roll_no}`} what="roll" />
          {money && (edit && !isMasked(k.ongkir_amount)
            ? <label className="block"><span className="field-label">Ongkir ditagihkan (Rp)</span>
              <MoneyInput className="field w-40 text-right tabular-nums" testId="krp-ongkir" showPreview={false} value={ongkir} onChange={(v) => setOngkir(v)} /></label>
            : <p>Ongkir ditagihkan <span className="tabular-nums">{formatCurrency(k.ongkir_amount)}</span></p>)}
          {open_ && canPost && (
            <div className="space-y-2 border-t border-kn-divider pt-3" data-testid="krp-actions">
              <div className="grid grid-cols-1 gap-3 sm:grid-cols-3" data-testid="krp-forward">
                <label className="block"><span className="field-label">Cara meneruskan</span>
                  <KNSelect data-testid="krp-mode" searchable={false} className="field w-full" value={effMode} onValueChange={(v) => setMode(v || "")} options={opsiMode} /></label>
                {effMode === "retur_beli"
                  ? <label className="block"><span className="field-label">Gudang asal roll</span><KNSelect data-testid="krp-warehouse" className="field w-full" value={warehouse} onValueChange={setWarehouse} placeholder="Pilih gudang" options={warehouses.map((w) => ({ value: w.id, label: [w.code, w.name].filter(Boolean).join(" · ") }))} /></label>
                  : <label className="block sm:col-span-2"><span className="field-label">Rujukan (nomor surat ke pihak)</span><input className="field w-full" data-testid="krp-reference" value={reference} onChange={(e) => setReference(e.target.value)} placeholder="Paling sedikit 3 huruf" /></label>}
              </div>
              {!bisaBeli && <p className="text-fs-12 text-kn-text-2" data-testid="krp-manual-only">{k.party_type === "pemasok" ? "Retur beli butuh pemasok yang diketahui dan izin retur beli. Teruskan secara manual." : "Klaim ini belum punya jalur retur beli. Tandai diteruskan manual dengan rujukan suratnya."}</p>}
              {k.status !== "diperiksa" && <p className="text-fs-12 text-kn-text-2">Tekan Periksa dulu, baru klaimnya bisa diteruskan.</p>}
            </div>
          )}
          {k.forwarded && Object.keys(k.forwarded).length > 0 && <p className="text-kn-text-2" data-testid="krp-forwarded">Diteruskan{k.forwarded.reference ? `: ${k.forwarded.reference}` : ""}{k.forwarded.purchase_return_number ? `, retur beli ${k.forwarded.purchase_return_number}` : ""}</p>}
        </div>
      )}
    </FormModal>
  );
}
