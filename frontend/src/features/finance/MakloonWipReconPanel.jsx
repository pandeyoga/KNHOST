/**
 * MakloonWipReconPanel (G6-A, MK-1) — seksi lipat Tutup Buku "WIP makloon & GR/IR": rekonsiliasi satu PT, keadaan hari
 * ini (`GET /finance/closing/wip-makloon`, izin `accounting.view`; `services/makloon_rekon_service.py`).
 *
 *   WIP 1-1350  = saldo akun vs barang di mitra (roll terikat langkah + roll yatim) + jasa murni tertunda.
 *   GR/IR 2-1150 = saldo akun dirinci per PO, per SPK makloon (dicocokkan ke tagihan jasa menunggu faktur), tak terhubung.
 * Selisih = buku besar − buku pembantu; angka "Rp ••••" bila nominal disamarkan untuk pelaku. Memuat / galat / kosong
 * dibedakan.
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import ErrorNotice from "../../components/ErrorNotice";
import apiErrorText from "../../utils/apiError";
import { formatCurrency } from "../../utils/formatters";

function Baris({ label, nilai, tegas = false, testId }) {
  return (
    <p className={`flex justify-between gap-3 ${tegas ? "font-bold" : ""}`} data-testid={testId}>
      <span className="text-kn-text-2">{label}</span><span className="tabular-nums">{formatCurrency(nilai)}</span>
    </p>
  );
}

export function statusCocok(blok) {
  if (!blok) return "";
  return blok.cocok ? "Cocok" : `Berselisih ${formatCurrency(blok.selisih)}`;
}

export default function MakloonWipReconPanel({ selectedEntity, refreshKey = 0 }) {
  const [data, setData] = useState(null);
  const [state, setState] = useState("idle");
  const [err, setErr] = useState("");
  const muat = useCallback(async () => {
    if (!selectedEntity || selectedEntity === "all") { setState("idle"); setData(null); return; }
    setState("loading"); setErr("");
    try {
      const r = await axios.get(`${API}/finance/closing/wip-makloon`, { params: { entity_id: selectedEntity } });
      setData(r.data); setState("ok");
    } catch (e) { setErr(apiErrorText(e, "Rekonsiliasi WIP makloon belum bisa dimuat.")); setState("error"); }
  }, [selectedEntity]);
  useEffect(() => { muat(); }, [muat, refreshKey]);

  if (!selectedEntity || selectedEntity === "all") {
    return <p className="text-fs-12 text-kn-text-2" data-testid="wip-recon-pick-pt">Pilih satu PT untuk melihat rekonsiliasi.</p>;
  }
  if (state === "loading" || state === "idle") return <p className="text-fs-12 text-kn-text-2" data-testid="wip-recon-loading">Memuat…</p>;
  if (state === "error") return <ErrorNotice message={err} onDismiss={() => setErr("")} testId="wip-recon-error" />;
  const w = data?.wip || {};
  const g = data?.gr_ir || {};
  return (
    <div className="grid gap-3 text-fs-12" data-testid="wip-recon">
      <div className="grid gap-3 sm:grid-cols-2">
        <section className="rounded-md border border-kn-divider p-3" data-testid="wip-recon-wip">
          <h4 className="mb-1 font-bold">WIP makloon {w.akun} · <span data-testid="wip-recon-wip-status">{statusCocok(w)}</span></h4>
          <Baris label="Saldo akun" nilai={w.saldo_akun} tegas testId="wip-recon-wip-saldo" />
          <Baris label="Barang di mitra — terikat langkah berjalan" nilai={w.terikat_langkah} />
          <Baris label="Barang di mitra — tidak terikat langkah (yatim)" nilai={w.roll_yatim} />
          <Baris label="Jasa murni belum menempel ke kain" nilai={w.jasa_murni_tertunda} />
          <Baris label="Buku pembantu" nilai={w.buku_pembantu} tegas />
          <Baris label="Selisih" nilai={w.selisih} tegas testId="wip-recon-wip-selisih" />
        </section>
        <section className="rounded-md border border-kn-divider p-3" data-testid="wip-recon-grir">
          <h4 className="mb-1 font-bold">GR/IR {g.akun} · <span data-testid="wip-recon-grir-status">{statusCocok(g)}</span></h4>
          <Baris label="Saldo akun" nilai={g.saldo_akun} tegas />
          <Baris label="Barang PO diterima belum ditagih" nilai={g.po} />
          <Baris label="Jasa makloon diterima belum difakturkan" nilai={g.makloon} />
          <Baris label="Tagihan jasa menunggu faktur (dokumen)" nilai={g.tagihan_jasa_menunggu_faktur} />
          <Baris label="Potongan kontrabon selisih 3-way (dokumen kontrabon)" nilai={g.potongan_kontrabon}
            testId="wip-recon-grir-potongan" />
          <Baris label="Tidak terhubung ke PO/SPK" nilai={g.tak_terhubung} />
          <Baris label="Selisih" nilai={g.selisih} tegas testId="wip-recon-grir-selisih" />
        </section>
      </div>
      <div className="table-wrap">
        <table className="data-table" data-testid="wip-recon-spk">
          <thead><tr><th>SPK</th><th>Status</th><th className="text-right">Barang di mitra</th>
            <th className="text-right">Jasa tertunda</th><th className="text-right">Nilai WIP sekarang</th></tr></thead>
          <tbody>
            {(data?.per_spk || []).map((s) => (
              <tr key={s.mko_id}><td className="font-mono">{s.mko_number}</td><td>{s.status}</td>
                <td className="text-right tabular-nums">{formatCurrency(s.nilai_di_mitra)}</td>
                <td className="text-right tabular-nums">{formatCurrency(s.jasa_murni_tertunda)}</td>
                <td className="text-right tabular-nums font-semibold">{formatCurrency(s.nilai_wip)}</td></tr>
            ))}
            {!(data?.per_spk || []).length && <tr><td colSpan={5} className="text-kn-text-2">Tidak ada barang di mitra makloon.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="text-kn-text-2">Keadaan hari ini ({data?.dinilai_per}); selisih = buku besar − buku pembantu.</p>
    </div>
  );
}
