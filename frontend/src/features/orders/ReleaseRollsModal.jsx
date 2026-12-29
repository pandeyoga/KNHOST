import { useEffect, useMemo, useState } from "react";
import { Unlock } from "lucide-react";
import FormModal from "../../components/FormModal";
import SearchInput from "../../components/SearchInput";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatDate, formatQty } from "../../utils/formatters";
import { kirimLepas } from "./lepasRoll";

/**
 * ReleaseRollsModal (AS-03) — melepas SEBAGIAN roll satu baris pesanan. Status pesanan tetap; kekurangannya jadi Pending;
 * alasan wajib. Submit → POST /sales-orders/{id}/items/{product_id}/release-rolls (izin inventory.pegging).
 *
 * G5-B — "Untuk pesanan": bawaannya pesanan yang menunggu paling lama (disebut namanya sebelum disimpan, dari
 * GET …/release-rolls/tujuan), atau pesanan Pending pilihan untuk toko yang mendesak; rollnya langsung ke sana.
 */
const nama = (o) => [o.number, o.customer_name].filter(Boolean).join(" · ");
/** Pesanan yang seharusnya mendapat, tetapi tidak kebagian lagi karena rollnya untuk `untuk` (hitungan server yang sama). */
export function terlewati(tujuan, untuk) {
  let sisa = Number(tujuan?.dilepas || 0) - Number(untuk?.qty || 0);
  return (untuk ? tujuan?.bawaan || [] : []).filter((o) => {
    if (o.so_id === untuk.so_id) return false;
    const kurang = o.qty > sisa + 0.01;
    sisa -= Math.min(Math.max(sisa, 0), o.qty);
    return kurang;
  });
}

export default function ReleaseRollsModal({ order, item, onClose, onDone }) {
  const satuan = item.unit || "";
  const rolls = useMemo(() => (order.allocations || [])
    .filter((a) => a.product_id === item.product_id)
    .flatMap((a) => (a.rolls || []).map((r) => ({
      id: r.roll_id, roll_no: r.roll_no, lot: r.lot, length: Number(r.length || 0),
      warehouse_name: a.warehouse_name,
    }))), [order, item]);
  const [sel, setSel] = useState([]);
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [untuk, setUntuk] = useState(null);        // null = yang menunggu paling lama
  const [cari, setCari] = useState("");
  const [tujuan, setTujuan] = useState(null);
  const [galatTujuan, setGalatTujuan] = useState("");

  const alamat = `${API}/sales-orders/${order.id}/items/${item.product_id}/release-rolls`;
  const kunci = sel.join(",");
  useEffect(() => {
    setGalatTujuan("");
    if (!kunci) { setTujuan(null); return undefined; }
    const batal = new AbortController();
    const t = setTimeout(async () => {
      try {
        const res = await axios.get(`${alamat}/tujuan`, { params: { roll_ids: kunci, q: cari }, signal: batal.signal });
        setTujuan(res.data);
      } catch (e) {
        if (!batal.signal.aborted) { setTujuan(null); setGalatTujuan(apiErrorText(e, "Daftar pesanan yang menunggu gagal dimuat.")); }
      }
    }, 250);
    return () => { clearTimeout(t); batal.abort(); };
  }, [alamat, kunci, cari]);

  const relQty = sel.reduce((s, id) => s + (rolls.find((r) => r.id === id)?.length || 0), 0);
  const toggle = (id) => setSel((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const bawaan = tujuan?.bawaan || [];
  const pilihan = tujuan?.pilihan || [];
  const lewat = terlewati(tujuan, untuk);
  // Pesanan yang sudah dipilih tetap tampil walau kata carinya berubah.
  const daftar = untuk && !pilihan.some((o) => o.so_id === untuk.so_id) ? [untuk, ...pilihan] : pilihan;

  const submit = async () => {
    setSaving(true); setError("");
    try {
      const res = await kirimLepas(order.id, item.product_id, { roll_ids: sel, reason: reason.trim(), untuk_pesanan: untuk?.so_id || "" });
      const d = res?.data?.dialihkan;
      if (d) {
        notifySuccess(`${sel.length} roll dilepas untuk ${d.number}`, d.qty > 0
          ? `${formatQty(d.qty)} ${satuan} sudah masuk ke ${d.number}.`
          : `${d.number} sedang dibuka orang lain. Rollnya sudah disisihkan dan masuk begitu pesanan itu ditutup.`);
      }
      onDone?.();
    } catch (e) {
      setError(apiErrorText(e, "Gagal melepas roll."));
    } finally { setSaving(false); }
  };

  return (
    <FormModal open onClose={onClose} title="Lepas roll" icon={Unlock} size="md"
      subtitle={`${item.product_name} · ${order.number}. Pesanannya tetap ada, kekurangannya menjadi Pending.`}
      testId="release-rolls-modal" onSubmit={submit} busy={saving} error={error}
      submitLabel={saving ? "Memproses…" : `Lepas ${sel.length} roll`}
      submitTestId="release-rolls-confirm" cancelTestId="release-rolls-cancel"
      submitDisabled={!sel.length || reason.trim().length < 5}>
      <div className="grid gap-4 text-fs-13">
        <div>
          <div className="max-h-[30vh] overflow-y-auto rounded-md border border-kn-divider">
            {rolls.length === 0 && <p className="px-3 py-4 text-center text-kn-text-2" data-testid="release-rolls-empty">Baris ini belum memegang roll.</p>}
            {rolls.map((r) => (
              <label key={r.id} className="flex min-h-[40px] cursor-pointer items-center gap-2 border-b border-kn-divider px-3 py-2 last:border-0">
                <input type="checkbox" checked={sel.includes(r.id)} onChange={() => toggle(r.id)} data-testid={`release-roll-${r.id}`} />
                <span className="min-w-0 flex-1">{r.roll_no || r.id}<span className="text-kn-text-2"> · lot {r.lot || "—"} · {r.warehouse_name}</span></span>
                <span className="whitespace-nowrap tabular-nums">{formatQty(r.length)} {satuan}</span>
              </label>
            ))}
          </div>
          <p className="mt-1.5 text-fs-12 text-kn-text-2">
            Dilepas <b data-testid="release-rolls-qty">{formatQty(relQty)} {satuan}</b> dari {formatQty(item.reserved_qty)} yang dipegang
            {sel.length > 0 && <span className="text-kn-warning-text">; {order.number} menjadi Pending {formatQty(Math.max(0, (item.backorder_qty || 0) + relQty))} {satuan}</span>}.
          </p>
        </div>

        <fieldset className="grid gap-1.5" data-testid="release-rolls-untuk">
          <legend className="mb-1.5 font-semibold">Untuk pesanan</legend>
          {!sel.length && <p className="text-kn-text-2">Pilih rollnya dulu untuk melihat pesanan yang menerimanya.</p>}
          {galatTujuan && <p role="alert" className="text-kn-danger-text" data-testid="release-rolls-untuk-error">{galatTujuan}</p>}
          {sel.length > 0 && (
            <>
              <label className="flex cursor-pointer items-start gap-2 rounded-md border border-kn-divider px-3 py-2">
                <input type="radio" name="lepas-untuk" className="mt-0.5" checked={!untuk} onChange={() => setUntuk(null)} data-testid="release-untuk-bawaan" />
                <span className="min-w-0 flex-1">Pesanan yang menunggu paling lama
                  <span className="block text-fs-12 text-kn-text-2" data-testid="release-untuk-bawaan-nama">
                    {!tujuan && !galatTujuan && "Memeriksa pesanan yang menunggu…"}
                    {tujuan && !bawaan.length && "Tidak ada pesanan lain yang menunggu barang ini. Rollnya menjadi stok bebas."}
                    {bawaan.map((o) => <span key={o.so_id} className="block">{nama(o)}: {formatQty(o.qty)} {satuan}</span>)}
                    {bawaan.length > 0 && tujuan.sisa > 0 && <span className="block">Sisanya {formatQty(tujuan.sisa)} {satuan} menjadi stok bebas.</span>}
                  </span>
                </span>
              </label>
              {(daftar.length > 0 || cari) && (
                <div className="rounded-md border border-kn-divider px-3 py-2">
                  <p className="mb-1.5">Atau pilih pesanan yang mendesak</p>
                  <SearchInput value={cari} onChange={setCari} placeholder="Cari nomor pesanan atau toko" testId="release-untuk-cari" className="w-full" />
                  <div className="mt-1.5 max-h-[26vh] overflow-y-auto">
                    {tujuan && !daftar.length && <p className="py-2 text-kn-text-2" data-testid="release-untuk-kosong">Tidak ada pesanan yang cocok.</p>}
                    {daftar.map((o) => (
                      <label key={o.so_id} className="flex min-h-[40px] cursor-pointer items-start gap-2 border-b border-kn-divider py-2 last:border-0">
                        <input type="radio" name="lepas-untuk" className="mt-0.5" checked={untuk?.so_id === o.so_id} onChange={() => setUntuk(o)}
                          data-testid={`release-untuk-${o.so_id}`} />
                        <span className="min-w-0 flex-1">{nama(o)}
                          <span className="block text-fs-12 text-kn-text-2">Menunggu {formatQty(o.butuh)} {satuan} sejak {formatDate(o.created_at)}; mendapat {formatQty(o.qty)} {satuan}</span>
                        </span>
                      </label>
                    ))}
                  </div>
                </div>
              )}
              {lewat.length > 0 && (
                <p className="text-fs-12 text-kn-warning-text" data-testid="release-untuk-lewat">
                  {lewat.map((o) => o.number).join(", ")} menunggu lebih lama dan jadi terlewati. Salesnya diberi tahu.
                </p>
              )}
            </>
          )}
        </fieldset>

        <label className="grid gap-1.5">
          <span className="font-semibold">Alasan (wajib, minimal 5 huruf)</span>
          <textarea className="textarea" rows="2" value={reason} onChange={(e) => setReason(e.target.value)}
            data-testid="release-rolls-reason" placeholder="Contoh: toko penerimanya harus menjahit minggu ini." />
        </label>
      </div>
    </FormModal>
  );
}
