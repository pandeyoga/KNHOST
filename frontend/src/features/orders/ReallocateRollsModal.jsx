import { useEffect, useMemo, useState } from "react";
import { Repeat } from "lucide-react";
import Button from "../../components/Button";
import DrafPerbaikan from "../../components/DrafPerbaikan";
import FormModal from "../../components/FormModal";
import { Pesan } from "../../components/Kotak";
import ErrorNotice from "../../components/ErrorNotice";
import axios, { API } from "../../services/apiClient";
import { formatQty } from "../../utils/formatters";
import { apiErrorText } from "../../utils/apiError";
import { tanyaPenyetuju } from "../pos/PilihanLot";

/**
 * ReallocateRollsModal — ALOKASI MANUAL Admin Sales (Ganti Roll) untuk 1 baris SO.
 * Roll lama tercentang (uncheck = dilepas kembali ke stok); roll available (FEFO)
 * bisa dipilih menggantikannya — roll terakhir otomatis DIPOTONG agar pas kebutuhan.
 * G1-D — toko "wajib satu lot": roll dari lot lain ditandai; menyimpannya butuh persetujuan toko yang dicatat di sini.
 * Submit → POST /sales-orders/{id}/items/{product_id}/reallocate (izin inventory.pegging).
 */
export default function ReallocateRollsModal({ order, item, onClose, onDone }) {
  const target = Math.round((Number(item.base_quantity || item.quantity) || 0) * 100) / 100;
  const currentRolls = useMemo(() => (order.allocations || [])
    .filter((a) => a.product_id === item.product_id)
    .flatMap((a) => (a.rolls || []).map((r) => ({
      id: r.roll_id, roll_no: r.roll_no, lot: r.lot, length: Number(r.length || 0),
      warehouse_name: a.warehouse_name, current: true,
    }))), [order, item]);

  const legacyAllocQty = useMemo(() => currentRolls.length > 0 ? 0 : (order.allocations || [])
    .filter((a) => a.product_id === item.product_id && !(a.rolls || []).length)
    .reduce((s, a) => s + Number(a.quantity || 0), 0), [order, item, currentRolls]);

  const [avail, setAvail] = useState([]);
  const [blocked, setBlocked] = useState([]);
  const [reco, setReco] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [lotRule, setLotRule] = useState(null);
  const [butuhToko, setButuhToko] = useState(null);   // penolakan 409 "lot berbeda" yang menunggu persetujuan toko
  const [sel, setSel] = useState(() => currentRolls.map((r) => r.id)); // urutan pilih dijaga
  const byId = useMemo(() => {
    const m = {};
    currentRolls.forEach((r) => { m[r.id] = r; });
    avail.forEach((r) => {
      if (!m[r.id]) m[r.id] = { id: r.id, roll_no: r.roll_no, lot: r.lot, grade: r.grade,
        length: Number(r.length_remaining || 0), warehouse_name: r.warehouse_name, current: false, other_lot: r.other_lot, di_perbaikan: r.di_perbaikan };
    });
    return m;
  }, [currentRolls, avail]);

  // P04 IMP-05 — kandidat berkelayakan dari server (status, pemilik, komitmen, picking, grade pelanggan, BS).
  useEffect(() => {
    axios.get(`${API}/sales-orders/${order.id}/items/${item.product_id}/roll-candidates`)
      .then((r) => {
        const items = r.data?.items || [];
        setAvail(items.filter((x) => x.eligible && !x.current && x.status === "available"));
        setBlocked(items.filter((x) => !x.eligible));
        setReco(r.data?.recommendation || null);
        setLotRule(r.data?.lot_rule || null);
      })
      .catch((e) => setError(e.response?.data?.detail || "Gagal memuat daftar roll."))
      .finally(() => setLoading(false));
  }, [item.product_id, order.id]);

  // Roll LAMA dihitung penuh (backend mempertahankannya utuh); roll BARU diambil
  // berurutan sebesar sisa kebutuhan — roll terakhir dipotong (cut) agar pas.
  const plan = useMemo(() => {
    const kept = sel.map((id) => byId[id]).filter((r) => r?.current);
    const news = sel.map((id) => byId[id]).filter((r) => r && !r.current);
    const keptQty = kept.reduce((s, r) => s + r.length, 0);
    let need = Math.max(0, Math.round((target - keptQty) * 100) / 100);
    const takes = {};
    news.forEach((r) => {
      const take = Math.round(Math.min(need, r.length) * 100) / 100;
      takes[r.id] = take;
      need = Math.round((need - take) * 100) / 100;
    });
    const total = Math.round((keptQty + news.reduce((s, r) => s + (takes[r.id] || 0), 0)) * 100) / 100;
    return { keptQty: Math.round(keptQty * 100) / 100, takes, total,
             shortage: Math.max(0, Math.round((target - total) * 100) / 100),
             excess: Math.max(0, Math.round((total - target) * 100) / 100) };
  }, [sel, byId, target]);

  const toggle = (id) => {
    setButuhToko(null);
    setSel((cur) => cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id]);
  };

  const submit = async () => {
    setSaving(true); setError("");
    const roll_lines = sel
      .map((id) => byId[id])
      .filter((r) => r && (r.current || (plan.takes[r.id] || 0) > 0))
      .map((r) => ({ roll_id: r.id, take_qty: r.current ? 0 : plan.takes[r.id] }));
    try {
      await axios.post(`${API}/sales-orders/${order.id}/items/${item.product_id}/reallocate`,
        { roll_lines });
      onDone?.();
    } catch (e) {
      const d = e.response?.data?.detail;
      setButuhToko(d?.code === "LOT_NEEDS_APPROVAL" && d.options?.length ? d : null);   // kosong = bukan dia yang mencatat
      setError(apiErrorText(e, "Gagal mengganti roll."));
      setSaving(false);
    }
  };
  const catatPersetujuan = async () => {
    const nama = await tanyaPenyetuju(butuhToko.message);
    if (nama === null) return;
    setSaving(true); setError("");
    try {
      await axios.post(`${API}/sales-orders/${order.id}/lot-approval`,
        { product_id: item.product_id, approved_by: nama, lots: butuhToko.lots || [] });
      setButuhToko(null);
    } catch (e) { setError(apiErrorText(e, "Persetujuan belum tercatat.")); setSaving(false); return; }
    await submit();
  };

  // 23 Okt — fungsi render, bukan komponen di dalam render (dulu tombol baris dibuat ulang tiap render → fokus
  // keyboard hilang setelah memilih roll).
  const renderRow = (r) => {
    const on = sel.includes(r.id);
    const take = r.current ? r.length : (plan.takes[r.id] || 0);
    const unused = on && !r.current && take <= 0;
    const satuan = item.base_unit || item.unit || "";
    return (
      <label key={r.id} className={`flex min-h-10 cursor-pointer items-start gap-2 border-b border-kn-divider px-3 py-2 last:border-0 max-sm:min-h-touch ${on ? "bg-kn-action-soft" : ""}`}>
        <input type="checkbox" className="mt-0.5" checked={on} onChange={() => toggle(r.id)} data-testid={`so-realloc-roll-${r.id}`} />
        <span className="min-w-0 flex-1">
          <span className="font-semibold">{r.roll_no || r.id}</span>
          <span className="text-kn-text-2"> · lot {r.lot || "—"}{r.grade ? ` · grade ${r.grade}` : ""}{r.warehouse_name ? ` · ${r.warehouse_name}` : ""}</span>
          {r.current && <span className="block text-fs-12 text-kn-success-text">Dipakai sekarang</span>}
          <DrafPerbaikan roll={r} className="block" />
          {lotRule?.mode === "strict_single" && r.other_lot && <span data-testid={`so-realloc-other-lot-${r.id}`} className="block text-fs-12 text-kn-warning-text">Lot lain, perlu persetujuan toko</span>}
          {unused && <span className="block text-fs-12 text-kn-text-2">Tidak terpakai, kebutuhan sudah penuh</span>}
        </span>
        <span className="shrink-0 text-right tabular-nums">
          {formatQty(r.length)} {satuan}
          {on && !r.current && take > 0 && take < r.length - 0.01 && (
            <span className="block text-fs-12 text-kn-warning-text">Dipotong, ambil {formatQty(take)}</span>
          )}
        </span>
      </label>
    );
  };

  const satuan = item.base_unit || item.unit || "";
  const JUDUL = "bg-kn-neutral-soft px-3 py-1.5 font-semibold text-kn-neutral";
  return (
    <FormModal open onClose={onClose} title="Ganti roll" icon={Repeat} testId="so-realloc-modal" busy={saving}
      subtitle={`${item.product_name} · kebutuhan ${formatQty(target)} ${satuan}`}
      footer={({ tutup }) => (
        <>
          <ErrorNotice message={error} testId="so-realloc-error" />
          {plan.shortage > 0.01 && (
            <p className="notice-bar warning">
              <span>Kurang <b>{formatQty(plan.shortage)}</b> {satuan}. Sisanya menjadi <b>Pending</b> (menunggu barang). Bila toko memang mengurangi rollnya, pakai Ubah pesanan supaya jumlah dan nilainya ikut turun.</span>
            </p>
          )}
          {plan.excess > 0.01 && (
            <p className="notice-bar warning">
              <span>Roll lama yang dipertahankan melebihi kebutuhan {formatQty(plan.excess)} {satuan}. Lepaskan salah satu bila ingin pas.</span>
            </p>
          )}
          <div className="kn-modal-actions">
            <span className="mr-auto text-fs-13 text-kn-text-2 max-sm:!flex-[1_1_100%]">Terisi{" "}
              <b data-testid="so-realloc-total" className="tabular-nums text-kn-text">{formatQty(plan.total)} / {formatQty(target)}</b> {satuan}</span>
            <Button onClick={tutup} disabled={saving}>Batal</Button>
            {butuhToko && (
              <Button testId="so-realloc-lot-approve" disabled={saving} onClick={catatPersetujuan}>Toko setuju lot berbeda</Button>
            )}
            <Button jenis="utama" testId="so-realloc-submit" sibuk={saving} disabled={sel.length === 0} onClick={submit}>Simpan pilihan roll</Button>
          </div>
        </>
      )}>
      <div className="grid gap-3 text-fs-13">
        {reco && (
          <p data-testid="so-realloc-recommendation" className="notice-bar info !mb-0">
            <span>{reco.grade ? <>Saran grade <b>{reco.grade}</b>: </> : null}{reco.reason}</span>
          </p>
        )}
        {legacyAllocQty > 0 && (
          <p data-testid="so-realloc-no-roll-detail" className="notice-bar warning !mb-0">
            <span>Baris ini tercatat teralokasi <b className="tabular-nums">{formatQty(legacyAllocQty)}</b> tanpa rincian roll (alokasi lama).
              Memilih roll di bawah lalu menyimpan menggantikannya dengan alokasi roll yang jelas.</span>
          </p>
        )}
        <div className="overflow-hidden rounded-md border border-kn-divider">
          {currentRolls.length > 0 && (
            <>
              <p className={JUDUL}>Roll saat ini (hilangkan centang untuk melepas)</p>
              {currentRolls.map((r) => renderRow(r))}
            </>
          )}
          <p className={`${JUDUL} border-t border-kn-divider`}>Roll tersedia milik PT ini, yang paling lama dulu</p>
          {loading ? <Pesan>Memuat roll…</Pesan>
            : avail.length === 0 ? <Pesan>Tidak ada roll tersedia lain untuk barang ini.</Pesan>
              : avail.filter((r) => !currentRolls.some((c) => c.id === r.id)).map((r) => renderRow(byId[r.id]))}
          {blocked.length > 0 && (
            <details data-testid="so-realloc-blocked" className="border-t border-kn-divider">
              <summary className={`cursor-pointer ${JUDUL}`}>Roll yang tidak bisa dipakai ({blocked.length}) dan sebabnya</summary>
              {blocked.slice(0, 40).map((r) => (
                <p key={r.id} data-testid={`so-realloc-blocked-${r.id}`} className="flex items-start gap-2 border-b border-kn-divider px-3 py-1.5 last:border-0">
                  <span className="font-semibold">{r.roll_no}</span>
                  <span className="text-kn-text-2">grade {r.grade || "—"} · {formatQty(r.length_remaining)}</span>
                  <span className="ml-auto text-right text-kn-warning-text">{r.reasons.join(", ")}</span>
                </p>
              ))}
            </details>
          )}
        </div>
      </div>
    </FormModal>
  );
}
