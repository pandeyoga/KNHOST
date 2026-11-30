/**
 * CustomerCardSections (MN-T3) — bagian baru **kartu pelanggan** (`Customer360Panel`): kepala empat angka, Pembayaran,
 * dan Kasus. Tiap bagian memanggil endpoint layar sumbernya sendiri (izin satu tempat) hanya bila bagiannya ada di
 * `sections_allowed` jawaban `…/360`; memuat / galat / kosong dibedakan, galat satu bagian tidak mengosongkan bagian lain.
 *
 *  · Kepala: "Eksposur" · "Plafon" (`GET /customers/{id}/exposure`, angka mesin = kotak Eksposur CR-T5) · "Lewat jatuh
 *    tempo" · "Titipan & saldo kredit" (`GET /customers/{id}/balance`, saldo tersimpan CR-T2). PT = PT aktif; mode
 *    Semua PT = PT pemilik data pelanggan, ditulis labelnya (N3, tanpa menjumlah lintas PT).
 *  · Pembayaran: `GET /ar-receipts?customer_id` (berhalaman, jumlah total), `GET /ar-receipts/deposit?entity_id`
 *    (G5-A T1 — titipan per PT; Semua PT = baris per PT),
 *    `GET /store-credit/ledger?customer_id` (`ar_receipt.view`).
 *  · Kasus: `GET /customers/{id}/card/cases` (`finance_case.view`; G4-A — berhalaman, Semua | Terbuka).
 *  · G5-A T7 (keputusan pemilik E5) — kartu angka keempat = **Posisi bersih** (`GET /customers/{id}/net-position`: piutang
 *    − uang muka pesanan − titipan − saldo kredit; kalimat server) dan baris rinciannya; diklik → bagian Rekening Koran
 *    (`onOpenStatement`). Semua PT = satu baris posisi bersih per PT (tidak dijumlah, N3). Komponen titipan tanpa izin
 *    kwitansi tampil "Rp ••••" (server). Kwitansi "Terima titipan" berlabel "Titipan (tanpa pesanan)"; kwitansi tunai yang
 *    uangnya masih di tangan pencatat bertanda "Belum disetor" / "Sudah disetor" (`setor` server).
 * Lebar tabel (kartu ±864 px; halaman CRM 1280 px kolom kanan ±686 px): kwitansi 5 kolom ±590 px; kasus 4 kolom ±500 px.
 */
import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Scale, Wallet, Wallet2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { MetricRow } from "../../components/ListPageParts";
import { formatCurrency, formatDate } from "../../utils/formatters";
import { DocPill, SectionState } from "../finance/cards/partyCards";
import { CardListBar, CardListBody, CardListFoot, useCardList } from "../finance/cards/cardListParts";   // G4-A
import { teksTitipanMenunggu, titipanSiap } from "../finance/payments/ReceivePaymentModal";   // G5-A R1 (T2 I-1)

const PAGE = 10;

/** G5-A T7 — label tanda setor kwitansi titipan tunai (`ar_receipt_service.SETOR`). */
export const LABEL_SETOR = { belum_disetor: "Belum disetor", sebagian_disetor: "Sebagian disetor", sudah_disetor: "Sudah disetor" };

export function CustomerCardHead({ customer, selectedEntity, entityLabel, onOpenStatement }) {
  const eid = selectedEntity && selectedEntity !== "all" ? selectedEntity : customer?.entity_id || "";
  const [state, setState] = useState({ loading: true, error: false, exposure: null, balance: null });
  const load = useCallback(async () => {
    setState((s) => ({ ...s, loading: true, error: false }));
    try {
      const params = eid ? { entity_id: eid } : {};
      const [ex, bal] = await Promise.all([
        axios.get(`${API}/customers/${customer.id}/exposure`, { params }),
        axios.get(`${API}/customers/${customer.id}/balance`, { params }),
      ]);
      setState({ loading: false, error: false, exposure: ex.data, balance: bal.data });
    } catch { setState({ loading: false, error: true, exposure: null, balance: null }); }
  }, [customer.id, eid]);
  useEffect(() => { load(); }, [load]);
  // G5-A T7 — posisi bersih per PT (dimuat sendiri: galatnya tidak mengosongkan angka lain).
  const allPt = !selectedEntity || selectedEntity === "all";
  const [net, setNet] = useState(null);
  useEffect(() => {
    let alive = true;
    axios.get(`${API}/customers/${customer.id}/net-position`, { params: allPt ? {} : { entity_id: selectedEntity } })
      .then((r) => { if (alive) setNet(r.data); })
      .catch(() => { if (alive) setNet(null); });
    return () => { alive = false; };
  }, [customer.id, selectedEntity, allPt]);
  const row = (k) => (state.exposure?.rows || []).find((r) => r.key === k) || {};
  const b = state.balance || {};
  const plafon = row("plafon");
  const satu = net?.single_entity ? (net.by_entity || [])[0] : null;
  const perPt = net && !net.single_entity ? net.by_entity || [] : [];
  return (
    <div data-testid="customer-card-head">
      <SectionState loading={state.loading && !state.exposure} error={state.error} onRetry={load} testId="customer-card-head">
        <MetricRow testId="customer-card-metrics" items={[
          { label: "Eksposur", value: formatCurrency(row("eksposur").amount || 0), icon: Scale, testId: "customer-card-exposure" },
          { label: "Plafon", value: plafon.amount === null || plafon.amount === undefined ? (plafon.note || "tanpa batas") : formatCurrency(plafon.amount),
            icon: Wallet, testId: "customer-card-limit" },
          { label: "Lewat jatuh tempo", value: formatCurrency(b.overdue_amount || 0), icon: AlertTriangle,
            hint: Number(b.days_overdue) > 0 ? `telat terlama ${b.days_overdue} hari` : "", testId: "customer-card-overdue" },
          { label: "Posisi bersih", value: satu ? formatCurrency(satu.bersih) : (perPt.length ? "per PT" : "—"), icon: Wallet2,
            hint: satu?.kalimat || (perPt.length ? "lihat baris per PT di bawah" : ""), onClick: onOpenStatement,
            testId: "customer-card-net" },
        ]} />
        {satu && (
          <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="customer-card-net-parts">
            Piutang {formatCurrency(satu.piutang)} − uang muka pesanan {formatCurrency(satu.uang_muka_pesanan)} − titipan{" "}
            {formatCurrency(satu.titipan)} − saldo kredit {formatCurrency(satu.saldo_kredit)}
            {Number(satu.titipan_menunggu) > 0 && (
              <span className="block" data-testid="customer-card-net-pending">
                Titipan siap pakai {formatCurrency(satu.titipan_siap)} · menunggu kepastian {formatCurrency(satu.titipan_menunggu)}
              </span>
            )}
          </p>
        )}
        {perPt.length > 0 && (
          <ul className="mt-1 divide-y divide-kn-divider text-fs-12" data-testid="customer-card-net-per-pt">
            {perPt.map((x) => (
              <li key={x.entity_id} className="flex flex-wrap justify-between gap-2 py-1">
                <span className="min-w-0 truncate">PT {x.label} · {x.kalimat}</span>
                <span className="whitespace-nowrap font-semibold tabular-nums">{formatCurrency(x.bersih)}</span>
              </li>
            ))}
            <li className="py-1 text-kn-text-2">Semua PT: posisi bersih per PT, tidak dijumlah lintas PT.</li>
          </ul>
        )}
        {entityLabel && <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="customer-card-head-pt">Angka untuk {entityLabel}.</p>}
      </SectionState>
    </div>
  );
}

function useLoad(fetcher, deps) {
  const [st, setSt] = useState({ loading: true, error: false, data: null });
  const load = useCallback(async () => {
    setSt((s) => ({ ...s, loading: true, error: false }));
    try { setSt({ loading: false, error: false, data: await fetcher() }); }
    catch { setSt({ loading: false, error: true, data: null }); }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);
  useEffect(() => { load(); }, [load]);
  return { ...st, reload: load };
}

export function CustomerPaymentsSection({ customerId, selectedEntity }) {
  const [page, setPage] = useState(1);
  const params = selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {};
  const rc = useLoad(async () => (await axios.get(`${API}/ar-receipts`, {
    params: { customer_id: customerId, page, page_size: PAGE, ...params } })).data, [customerId, page, selectedEntity]);
  // G5-A T1 (keputusan pemilik M1) — titipan PER PT: PT aktif; Semua PT = baris per PT (tidak dijumlah, N3).
  const dep = useLoad(async () => (await axios.get(`${API}/ar-receipts/deposit`, {
    params: { customer_id: customerId, ...params } })).data, [customerId, selectedEntity]);
  const sc = useLoad(async () => (await axios.get(`${API}/store-credit/ledger`, {
    params: { customer_id: customerId, ...params } })).data || [], [customerId, selectedEntity]);
  const items = rc.data?.items || [];
  const total = Number(rc.data?.total || 0);
  const pages = Math.max(1, Math.ceil(total / PAGE));
  return (
    <div className="space-y-3" data-testid="customer-card-payments">
      <div>
        <div className="mb-1 flex items-center justify-between gap-2">
          <h4 className="text-fs-13 font-bold">Kwitansi</h4>
          {!rc.loading && !rc.error && <span className="text-fs-12 text-kn-text-2" data-testid="customer-card-receipts-total">{total} kwitansi</span>}
        </div>
        <SectionState loading={rc.loading} error={rc.error} empty={!items.length} onRetry={rc.reload} testId="customer-card-receipts">
          <div className="table-wrap">
            <table className="data-table head-wrap" data-testid="customer-card-receipts-table">
              <thead><tr><th>Nomor</th><th>Tanggal</th><th>Cara bayar</th><th>Status</th><th className="text-right">Nominal</th></tr></thead>
              <tbody>
                {items.map((r) => (
                  <tr key={r.id} data-testid={`customer-card-receipt-${r.id}`}>
                    <td className="whitespace-nowrap font-semibold">
                      {r.number}
                      {r.jadikan_titipan && <span className="block text-fs-12 font-normal text-kn-text-2" data-testid={`customer-card-receipt-titipan-${r.id}`}>Titipan (tanpa pesanan)</span>}
                    </td>
                    <td className="whitespace-nowrap">{formatDate(r.receipt_date || r.created_at)}</td>
                    <td>{r.method_label || r.method || "—"}</td>
                    <td>
                      <DocPill status={r.status === "void" ? "void" : "posted"} label={r.status === "void" ? "Dibatalkan" : "Tercatat"} />
                      {r.status !== "void" && LABEL_SETOR[r.setor] && (
                        <span className="mt-0.5 block" data-testid={`customer-card-receipt-setor-${r.id}`}>
                          <DocPill status={r.setor === "sudah_disetor" ? "done" : "pending"} label={LABEL_SETOR[r.setor]} />
                        </span>
                      )}
                    </td>
                    <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(r.amount)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {pages > 1 && (
            <div className="mt-1 flex items-center justify-end gap-2 text-fs-12" data-testid="customer-card-receipts-pager">
              <span className="tabular-nums text-kn-text-2">Halaman {page} / {pages}</span>
              <button type="button" className="secondary-button btn-sm" disabled={page <= 1} onClick={() => setPage(page - 1)}>Sebelumnya</button>
              <button type="button" className="secondary-button btn-sm" disabled={page >= pages} onClick={() => setPage(page + 1)}>Berikutnya</button>
            </div>
          )}
        </SectionState>
      </div>
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="rounded-md border border-kn-divider p-3" data-testid="customer-card-deposit-box">
          <p className="field-label">Titipan pelanggan</p>
          <SectionState loading={dep.loading} error={dep.error} onRetry={dep.reload} testId="customer-card-deposit-state">
            {dep.data?.entity_id === "all" ? (
              <ul className="divide-y divide-kn-divider text-fs-12" data-testid="customer-card-deposit-per-pt">
                {(dep.data?.by_entity || []).filter((x) => Number(x.deposit_balance) !== 0).map((x) => (
                  <li key={x.entity_id} className="flex justify-between gap-2 py-1">
                    <span className="min-w-0 truncate">{x.label}{Number(x.deposit_pending) > 0
                      ? ` · menunggu kepastian ${formatCurrency(x.deposit_pending)}` : ""}</span>
                    <span className="whitespace-nowrap tabular-nums">{formatCurrency(x.deposit_balance)}</span>
                  </li>
                ))}
                {!(dep.data?.by_entity || []).some((x) => Number(x.deposit_balance) !== 0) && <li className="py-1 text-kn-text-2">Tidak ada titipan.</li>}
              </ul>
            ) : (
              <>
                <p className="whitespace-nowrap text-fs-16 font-bold tabular-nums" data-testid="customer-card-deposit-amount">{formatCurrency(dep.data?.deposit_balance || 0)}</p>
                {titipanSiap(dep.data).menunggu > 0 && (
                  <p className="text-fs-12 text-kn-text-2" data-testid="customer-card-deposit-pending">
                    Siap pakai {formatCurrency(titipanSiap(dep.data).siap)}. {teksTitipanMenunggu(titipanSiap(dep.data))}
                  </p>
                )}
              </>
            )}
            <p className="text-fs-12 text-kn-text-2">Titipan hanya bisa dipakai di PT tempat uangnya diterima.</p>
          </SectionState>
        </div>
        <div className="rounded-md border border-kn-divider p-3" data-testid="customer-card-store-credit">
          <p className="field-label">Saldo kredit (mutasi)</p>
          <SectionState loading={sc.loading} error={sc.error} empty={!(sc.data || []).length} onRetry={sc.reload} testId="customer-card-store-credit-state">
            <ul className="divide-y divide-kn-divider text-fs-12">
              {(sc.data || []).slice(0, 5).map((m, i) => (
                <li key={m.id || i} className="flex justify-between gap-2 py-1">
                  <span className="min-w-0 truncate">{formatDate(m.created_at)} · {m.note || m.kind || "Mutasi"}</span>
                  <span className="whitespace-nowrap tabular-nums">{formatCurrency(m.amount)}</span>
                </li>
              ))}
            </ul>
            <p className="text-fs-12 text-kn-text-2">{(sc.data || []).length} mutasi</p>
          </SectionState>
        </div>
      </div>
    </div>
  );
}

/** G4-A (E3) — kasus keuangan pelanggan lewat pintu kartu berhalaman `GET /customers/{id}/card/cases`
 *  (`finance_case.view`; "Tampilkan: Semua | Terbuka", bawaan Semua). */
export function CustomerCasesSection({ customerId, selectedEntity }) {
  const list = useCardList(`/customers/${customerId}/card/cases`, { tampilKey: "kasus",
    params: selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {} });
  return (
    <div data-testid="customer-card-cases">
      <h4 className="mb-1 text-fs-13 font-bold">Kasus keuangan</h4>
      <CardListBar testId="customer-card-cases" label="kasus" total={list.total} q={list.q} onQ={list.setQ}
        tampil={list.tampil} onTampil={list.setTampil} placeholder="Cari nomor kasus" />
      <CardListBody list={list} testId="customer-card-cases" empty="Belum ada kasus keuangan." emptyOpen="Tidak ada kasus terbuka.">
        <div className="table-wrap">
          <table className="data-table head-wrap" data-testid="customer-card-cases-table">
            <thead><tr><th>Nomor</th><th>Jenis</th><th>Status</th><th className="text-right">Nilai</th></tr></thead>
            <tbody>
              {list.items.map((c) => (
                <tr key={c.id} data-testid={`customer-card-case-${c.id}`}>
                  <td className="whitespace-nowrap font-semibold">{c.number}</td>
                  <td>{c.case_type_label || c.case_type}</td>
                  <td><DocPill status={c.status} /></td>
                  <td className="whitespace-nowrap text-right tabular-nums">{formatCurrency(c.amount)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </CardListBody>
      <CardListFoot list={list} testId="customer-card-cases" label="kasus" />
    </div>
  );
}
