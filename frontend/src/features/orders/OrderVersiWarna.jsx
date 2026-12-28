import { useCallback, useEffect, useState } from "react";
import { Palette } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { can } from "../../config/roles";
import { askChoice, askText } from "../../services/confirmService";
import { apiErrorText } from "../../utils/apiError";
import { formatDateTime, formatQty } from "../../utils/formatters";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import { tanyaPenyetujuVersi } from "../pos/pilihanVersi";

/**
 * VP-3 (keputusan pemilik 1 dan 3) — versi warna satu pesanan, sama untuk komputer & HP:
 *  · sisa yang menunggu versinya sedangkan versi lain ada → ditawarkan ke toko;
 *  · persetujuan toko atas pesanan yang mencampur versi, beserta tombol "Toko batal setuju" selama belum dikirim;
 *  · versi yang tertahan karena tokonya tidak (jadi) setuju.
 * Pesanan yang warnanya hanya satu versi tidak menampilkan apa pun dan tidak menghubungi server.
 */
const versiKata = (xs) => (xs || []).map((n) => `versi ${n}`).join(" dan ");

export default function OrderVersiWarna({ order, user, onChanged, testPrefix = "order-versi" }) {
  const [data, setData] = useState(null);
  const [galat, setGalat] = useState("");
  const [busy, setBusy] = useState("");
  const [msg, setMsg] = useState(null);
  const ada = (order.items || []).some((i) => i.versi_warna);
  const muat = useCallback(() => axios.get(`${API}/sales-orders/${order.id}/versi`).then((r) => { setData(r.data); setGalat(""); })
    .catch((e) => setGalat(apiErrorText(e, "Versi warna pesanan ini tidak bisa dimuat."))), [order.id]);
  useEffect(() => { if (ada) muat(); }, [ada, muat, order.updated_at, order.status]);
  if (!ada || (!data && !galat)) return null;
  const boleh = Boolean(data?.can_record) && (can(user?.permissions, "finance_amendment", "propose") || can(user?.permissions, "order", "override"));
  const satuan = (pid) => { const i = (order.items || []).find((x) => x.product_id === pid) || {}; return i.base_unit || i.unit || ""; };

  const jalankan = async (tanda, kirim) => {
    setBusy(tanda); setMsg(null);
    try {
      const r = await kirim();
      setMsg({ ok: r.data?.status !== "tertahan", text: r.data?.message || "Tersimpan." });
      onChanged?.(); await muat();
    } catch (e) { setMsg({ ok: false, text: apiErrorText(e, "Belum tersimpan. Coba lagi.") }); } finally { setBusy(""); }
  };
  const tawarkan = async (w, v) => {
    const nama = await tanyaPenyetujuVersi(`${w.product_name}: ${v.label.toLowerCase()} ada ${formatQty(v.siap)} ${w.unit}, pesanan ini masih kurang ${formatQty(w.qty)} ${w.unit}. Warnanya bisa sedikit beda.`);
    if (nama !== null) await jalankan(`${w.product_id}:${v.product_id}`, () => axios.post(`${API}/sales-orders/${order.id}/versi-approval`, { product_id: w.product_id, to_product_id: v.product_id, approved_by: nama }));
  };
  const setujui = async (h) => {
    const nama = await tanyaPenyetujuVersi(`${h.product_name}: ${versiKata(h.versi)} dikirim dalam satu pesanan.`);
    if (nama !== null) await jalankan(h.product_ids[0], () => axios.post(`${API}/sales-orders/${order.id}/versi-approval`, { product_id: h.product_ids[0], approved_by: nama }));
  };
  const cabut = async (a) => {
    const isi = (order.items || []).filter((i) => (a.product_ids || []).includes(i.product_id));
    let tetap = "";
    if (isi.length > 1) {
      tetap = await askChoice({ title: "Versi mana yang tetap dikirim?", message: "Versi lainnya dikeluarkan dari pesanan dan jumlahnya menunggu versi yang dipilih.", testId: "versi-tetap",
        choices: isi.map((i) => ({ key: i.product_id, label: `Versi ${i.versi_warna}`, description: `${formatQty(i.reserved_qty)} ${satuan(i.product_id)} sudah dicadangkan` })) });
      if (!tetap) return;
    }
    const alasan = await askText({ title: "Toko batal setuju?", message: `${a.approved_by} tadinya setuju ${versiKata(a.versi)} dalam satu pesanan.`, reasonLabel: "Kenapa toko tidak jadi setuju", reasonMinLength: 3,
      confirmLabel: "Cabut persetujuan", testId: "versi-cabut" });
    if (alasan !== null) await jalankan(a.id, () => axios.post(`${API}/sales-orders/${order.id}/versi-approval/${a.id}/cabut`, { reason: alasan, keep_product_id: tetap }));
  };
  const satukan = (h) => jalankan(h.approval_id, () => axios.post(`${API}/sales-orders/${order.id}/versi-approval/${h.approval_id}/cabut`, {}));

  const { waiting = [], held = [], approvals = [], locked = "" } = data || {};
  if (!waiting.length && !held.length && !approvals.length && !msg && !galat) return null;
  const bisaDicabut = (a) => boleh && a.jenis === "campur" && !a.dicabut && !["shipped", "delivered", "completed", "closed", "cancelled", "expired", "rejected"].includes(order.status);
  return (
    <section data-testid={`${testPrefix}-panel`} className="rounded-md border border-kn-divider bg-white p-2.5">
      <p className="flex items-center gap-1.5 text-fs-12 font-semibold text-kn-text"><Palette size={13} className="text-kn-warning-text" aria-hidden="true" /> Versi warna</p>
      {galat && <ErrorNotice testId={`${testPrefix}-galat`} message={galat} onRetry={muat} />}
      {held.map((h) => (
        <div key={h.product_ids.join()} data-testid={`${testPrefix}-tahan`} className="mt-1.5 rounded-md bg-kn-danger-soft px-2.5 py-2">
          <p className="text-fs-12 text-kn-danger-text">{h.text}</p>
          {boleh ? (
            <div className="mt-1.5 flex flex-wrap gap-2">
              <Button kecil sibuk={busy === h.product_ids[0]} disabled={!!busy} onClick={() => setujui(h)} testId={`${testPrefix}-setujui`}>Toko setuju campur</Button>
              {h.approval_id && <Button kecil sibuk={busy === h.approval_id} disabled={!!busy} onClick={() => satukan(h)} testId={`${testPrefix}-satukan`}>Satukan versi</Button>}
            </div>
          ) : <p className="mt-1 text-fs-12 font-semibold text-kn-danger-text">Minta sales pesanan ini membereskannya.</p>}
        </div>))}
      {waiting.map((w) => (
        <div key={w.product_id} data-testid={`${testPrefix}-tunggu-${w.product_id}`} className="mt-1.5 rounded-md bg-kn-warning-soft px-2.5 py-2">
          <p className="text-fs-12 text-kn-warning-text">{w.text}</p>
          {locked ? <p className="mt-1 text-fs-12 text-kn-warning-text">{locked}</p> : boleh ? (
            <div className="mt-1.5 flex flex-wrap gap-2">
              {w.others.map((v) => <Button key={v.product_id} kecil sibuk={busy === `${w.product_id}:${v.product_id}`} disabled={!!busy} onClick={() => tawarkan(w, v)}
                testId={`${testPrefix}-tawarkan-${v.versi}`}>Tawarkan {v.label.toLowerCase()}</Button>)}
            </div>
          ) : <p className="mt-1 text-fs-12 font-semibold text-kn-warning-text">Minta sales menanyakannya ke toko.</p>}
        </div>))}
      {msg && <p role="status" data-testid={`${testPrefix}-pesan`} className={`mt-1.5 text-fs-12 ${msg.ok ? "text-kn-success-text" : "text-kn-danger-text"}`}>{msg.text}</p>}
      {approvals.map((a) => (
        <div key={a.id} data-testid={`${testPrefix}-riwayat-${a.id}`} className="mt-1.5 flex flex-wrap items-start justify-between gap-x-3 gap-y-1 text-fs-12 text-kn-text-2">
          <p className="min-w-0 flex-1 basis-52">
            <b className="text-kn-text">{a.approved_by}</b> (toko) setuju {a.product_name} {a.jenis === "ganti" ? `diganti ke versi lain (${versiKata(a.versi)})` : `memakai ${versiKata(a.versi)}`}. Dicatat {a.by}, {formatDateTime(a.at)}{a.note ? `. ${a.note}` : ""}
            {a.dicabut && <span className="block text-kn-danger-text" data-testid={`${testPrefix}-dicabut-${a.id}`}>Tidak jadi setuju: {a.dicabut.reason}. Dicatat {a.dicabut.by}, {formatDateTime(a.dicabut.at)}</span>}
          </p>
          {bisaDicabut(a) && <Button kecil sibuk={busy === a.id} disabled={!!busy} onClick={() => cabut(a)} testId={`${testPrefix}-cabut-${a.id}`}>Toko batal setuju</Button>}
        </div>))}
    </section>
  );
}
