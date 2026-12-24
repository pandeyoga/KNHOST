/**
 * ExpenseCategoriesView — Pengaturan › Keuangan & Pajak › Kategori Beban: kategori pengeluaran kas kecil → akun beban
 * (dipakai saat pertanggungjawaban disahkan: beban per kategori bertambah, Kas Kecil berkurang).
 *
 * Fase 3 · P2 (D-02) — satu layar untuk koleksi `expense_categories`: tabel berlapis (`EntityMasterKindPanel`) + pemilih akun
 * beban (`/gl/accounts`, kode 6-xxxx). Hak tulis = `cash_settlement.manage` (dihitung server).
 *
 * Data kembar (Q5): kategori aktif di lapisan yang sama yang memakai akun SAMA (mis. "Office Supplies" & "ATK") hanya
 * DIPERINGATKAN, tidak digabung otomatis. G7-L6 — empat pita penjelasan menjadi satu ikon ?; akun ditulis namanya;
 * kategori kembar disebut di satu baris yang bisa diklik menjadi saringan.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { AlertTriangle } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import Button from "../../components/Button";
import LinkCard from "../../components/LinkCard";
import EntityMasterKindPanel from "../settings/masters/EntityMasterKindPanel";

/** Kelompok kategori aktif yang memakai akun sama di lapisan yang sama (global / satu PT). */
export function sharedAccountGroups(rows) {
  const by = {};
  (rows || []).filter((r) => r.active !== false && r.account_code).forEach((r) => {
    const k = `${r.entity_scope === "global" ? "global" : r.entity_id}::${r.account_code}`;
    (by[k] = by[k] || []).push(r);
  });
  return Object.values(by).filter((list) => list.length > 1)
    .map((list) => ({ account: list[0].account_code, labels: list.map((r) => r.label || r.code) }));
}

const BANTUAN = "Akun beban yang bertambah saat pertanggungjawaban kas kecil disahkan; lawannya selalu Kas Kecil. Akun baru berlaku untuk "
  + "pertanggungjawaban berikutnya, jurnal lama tidak berubah.";

export default function ExpenseCategoriesView({ selectedEntity, entities = [] }) {
  const [accounts, setAccounts] = useState([]);
  const [rows, setRows] = useState([]);
  const [kembar, setKembar] = useState(false);

  const loadSide = useCallback(async () => {
    const [a, c] = await Promise.all([
      axios.get(`${API}/gl/accounts`).catch(() => ({ data: [] })),
      axios.get(`${API}/entity-masters/expense-categories`, { params: { include_inactive: false } }).catch(() => ({ data: {} })),
    ]);
    setAccounts(Array.isArray(a.data) ? a.data : (a.data?.items || []));
    setRows(c.data?.rows || []);
  }, []);
  useEffect(() => { loadSide(); }, [loadSide, selectedEntity]);

  // Akun beban yang bisa dijurnal (kode 6-xxxx); akun tersimpan di luar daftar tetap tampil berlabel.
  const accountOptions = useMemo(() => accounts
    .filter((a) => (a.is_postable ?? a.is_active ?? true) && String(a.code || "").startsWith("6"))
    .map((a) => ({ value: a.code, label: `${a.name} (${a.code})` })), [accounts]);
  const namaAkun = useCallback((code) => accounts.find((a) => a.code === code)?.name || "", [accounts]);
  const twins = useMemo(() => sharedAccountGroups(rows), [rows]);
  const akunKembar = useMemo(() => new Set(twins.map((t) => t.account)), [twins]);

  return (
    <div data-testid="expense-categories-view">
      <EntityMasterKindPanel kind="expense-categories" entities={entities} selectedEntity={selectedEntity}
        testId="excat-panel" includeInactive onChanged={loadSide} hintOverride={BANTUAN}
        fieldOptions={{ account_code: accountOptions.length ? accountOptions : undefined }}
        selKolom={{
          account_code: (r) => (r.account_code ? <>{namaAkun(r.account_code) || "Akun tidak ada di daftar"} <span className="text-kn-text-2">{r.account_code}</span></> : "Belum dipilih"),
          active: (r) => (r.active === false ? "Nonaktif" : "Aktif"),
        }}
        saringBaris={kembar && twins.length ? (r) => r.active !== false && akunKembar.has(r.account_code) : null} onLepasSaring={() => setKembar(false)}
        notice={twins.length > 0 ? (
          <p className="cfg-pita" data-testid="excat-twin-warning">
            <AlertTriangle size={14} className="shrink-0 text-kn-warning-text" aria-hidden="true" />
            <span>{twins.map((t) => `${t.labels.join(" dan ")} memakai akun yang sama${namaAkun(t.account) ? `, ${namaAkun(t.account)}` : ""}`).join("; ")}. Mungkin kategori kembar.</span>
            <Button kecil testId="excat-twin-filter" onClick={() => setKembar((v) => !v)}>{kembar ? "Tampilkan semua" : "Lihat kategorinya"}</Button>
          </p>
        ) : null} />
      <LinkCard testId="excat-mapping-link" what="Akun untuk penjualan, pembelian, dan kas" className="mt-3"
        where="Pengaturan › Keuangan & Pajak › Pemetaan Akun" view="gl-account-mappings" hideWhenDenied />
    </div>
  );
}
