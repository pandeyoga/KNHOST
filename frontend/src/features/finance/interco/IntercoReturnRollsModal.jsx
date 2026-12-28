/**
 * IntercoReturnRollsModal — P1-A. Ganti roll retur antar-PT selama barangnya belum berangkat.
 *
 * Retur yang disetujui menahan rollnya. Bila salah satunya ternyata tidak bisa dikirim (rusak, salah pilih, atau terjual pada retur
 * lama yang belum ditahan), rollnya diganti di sini: jumlah dan nilai returnya tetap, jadi jurnalnya tidak berubah.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import FormModal from "../../../components/FormModal";
import LoadingLine from "../../../components/LoadingLine";
import ResponsiveTable from "../../../components/ResponsiveTable";
import TandaJanjiRoll from "../../../components/TandaJanjiRoll";
import useIntentKey from "../../../hooks/useIntentKey";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";
import { moneyPost } from "../../../utils/moneyRequest";

const jumlah = (rolls, pilih) => Math.round(rolls.filter((r) => pilih.includes(r.roll_id)).reduce((a, r) => a + Number(r.qty || 0), 0) * 100) / 100;

export default function IntercoReturnRollsModal({ ret, onClose, onDone }) {
  const [lines, setLines] = useState(null);
  const [pilih, setPilih] = useState({});      // { nomor baris: [roll_id] }
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const kirim = useRef(false);
  const niat = useIntentKey("icr-ganti-roll");

  const muat = useCallback(async () => {
    setErr("");
    try {
      const { data } = await axios.get(`${API}/interco/returns/${ret.id}/ganti-roll`);
      setLines(data.lines || []);
      setPilih(Object.fromEntries((data.lines || []).map((l, i) => [i, l.rolls.filter((r) => r.dipakai).map((r) => r.roll_id)])));
    } catch (e) { setErr(apiErrorText(e)); setLines((s) => s || []); }
  }, [ret.id]);
  useEffect(() => { muat(); }, [muat]);

  const kurang = (lines || []).some((l, i) => jumlah(l.rolls, pilih[i] || []) + 0.01 < Number(l.quantity));
  const simpan = async () => {
    if (kirim.current) return;
    kirim.current = true; setBusy(true); setErr("");
    const body = { items: lines.map((l, i) => ({ product_id: l.product_id, roll_ids: pilih[i] || [] })) };
    try {
      const { data } = await niat.send({ id: ret.id, ...body }, (k) => moneyPost(`${API}/interco/returns/${ret.id}/ganti-roll`, body, k));
      onDone?.(data);
    } catch (e) { setErr(apiErrorText(e)); }
    finally { kirim.current = false; setBusy(false); }
  };
  const tukar = (i, id) => setPilih((s) => ({ ...s, [i]: (s[i] || []).includes(id) ? s[i].filter((x) => x !== id) : [...(s[i] || []), id] }));

  return (
    <FormModal open onClose={onClose} size="lg" testId="interco-ret-roll-modal" title={`Ganti roll retur ${ret.number}`}
      subtitle="Jumlah dan nilai returnya tetap. Roll yang dilepas kembali tersedia."
      onSubmit={simpan} submitLabel="Simpan roll" busy={busy} error={err} submitDisabled={!lines?.length || kurang}
      submitTestId="interco-ret-roll-simpan" cancelTestId="interco-ret-roll-batal">
      {!lines ? <LoadingLine text="Memuat roll…" testId="interco-ret-roll-memuat" /> : (
        <div className="space-y-4">
          {ret.status === "approved" && ret.warehouse_transfer_status === "waiting_approval" && (
            <p className="notice-bar warning" data-testid="interco-ret-roll-tugas">Tugas gudang {ret.warehouse_transfer_code} ditutup. Buat lagi sesudah rollnya diganti.</p>
          )}
          {lines.map((l, i) => {
            const mine = pilih[i] || [];
            const total = jumlah(l.rolls, mine);
            return (
              <section key={`${l.product_id}-${i}`} data-testid={`interco-ret-roll-baris-${i}`}>
                <p className="mb-2 text-fs-14 font-semibold">{l.product_name || l.sku}
                  <span className={`ml-2 text-fs-12 font-normal ${total + 0.01 < Number(l.quantity) ? "text-kn-warning-text" : "text-kn-text-2"}`} data-testid={`interco-ret-roll-total-${i}`}>
                    dipilih {formatQty(total)} dari {formatQty(l.quantity)} {l.unit}</span></p>
                <ResponsiveTable testId={`interco-ret-roll-tabel-${i}`} terpilih={(r) => mine.includes(r.roll_id)} what="roll" rows={l.rolls} rowKey="roll_id" empty="Tidak ada roll yang bisa menggantikan."
                  columns={[
                    { key: "roll_no", header: "Roll", render: (r) => (
                      <label className="inline-flex cursor-pointer items-center gap-2 font-semibold">
                        <input type="checkbox" checked={mine.includes(r.roll_id)} onChange={() => tukar(i, r.roll_id)} data-testid={`interco-ret-roll-${r.roll_id}`} />
                        {r.roll_no || "—"}
                      </label>) },
                    { key: "lot", header: "Lot", mobile: "subtitle" },
                    { key: "grade", header: "Grade" },
                    { key: "qty", header: "Panjang", align: "right", mobile: "amount", render: (r) => `${formatQty(r.qty)} ${r.unit || l.unit}` },
                    { key: "ket", header: "Keterangan", mobile: "badge", render: (r) => (r.dipakai ? "Dipakai retur ini" : <TandaJanjiRoll nomor={r.dijanjikan_ke} />) },
                  ]} />
              </section>
            );
          })}
        </div>
      )}
    </FormModal>
  );
}
