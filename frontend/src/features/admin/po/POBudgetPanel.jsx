/**
 * POBudgetPanel (R6.3) — kontrol anggaran di form buat PO.
 * Memilih tag anggaran (akun COA / kategori beban) + pratinjau sisa anggaran
 * via POST /api/finance/budget-check (nilai dasar = DPP PO).
 * Props: formData, setFormData, dppAmount, entityId
 */
import { useCallback, useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import KNSelect from "../../../components/KNSelect";
import { formatCurrency, formatDecimal } from "../../../utils/formatters";
import { Bagian, Isian } from "../../purchasing/daftarBagian";

export default function POBudgetPanel({ formData, setFormData, dppAmount = 0, entityId = "" }) {
  const [keys, setKeys] = useState({ accounts: [], categories: [], default_po_account: "" });
  const [check, setCheck] = useState(null);
  const [err, setErr] = useState("");

  useEffect(() => {
    axios.get(`${API}/finance/budget-keys`, { params: entityId ? { entity_id: entityId } : {} })
      .then((r) => setKeys(r.data || {}))
      .catch(() => setErr("akses"));
  }, [entityId]);

  const dim = formData.budget_dimension || "account";
  const key = formData.budget_key || "";
  // PK-39 — akun bawaan = pemetaan persediaan PT dari server (dulu konstanta 1-1300).
  const effKey = key || (dim === "account" ? (keys.default_po_account || "") : "");

  const runCheck = useCallback(async () => {
    if (!effKey || dppAmount <= 0) { setCheck(null); return; }
    try {
      const r = await axios.post(`${API}/finance/budget-check`, {
        ...(entityId ? { entity_id: entityId } : {}),
        dimension: dim, key: effKey, amount: dppAmount,
        date: formData.expected_delivery_date || "",
      });
      setCheck(r.data); setErr("");
    } catch (e) {
      setCheck(null);
      setErr(e.response?.status === 403 ? "akses" : "");
    }
  }, [dim, effKey, dppAmount, entityId, formData.expected_delivery_date]);

  useEffect(() => { const t = setTimeout(runCheck, 450); return () => clearTimeout(t); }, [runCheck]);

  if (err === "akses") return null;   // role tanpa permission budget → panel disembunyikan

  const opts = dim === "account"
    ? [{ value: "", label: `${keys.default_po_account || "Akun persediaan"} (bawaan)` },
       ...(keys.accounts || []).map((a) => ({ value: a.code, label: `${a.code} · ${a.name}` }))]
    : [{ value: "", label: "Pilih kategori beban" },
       ...(keys.categories || []).map((c) => ({ value: c.code, label: `${c.label} (${c.account_code || "—"})` }))];

  const mode = check?.mode || "warn";
  const over = !!check?.over;
  const blocked = !!check?.blocked;
  const nada = mode === "off" ? "info" : blocked ? "danger" : over ? "warning" : "success";
  const kalimat = mode === "off" ? "Anggaran hanya dipantau, tidak menahan PO."
    : blocked ? "PO ini akan ditolak karena melebihi anggaran." : over ? "Melebihi anggaran. PO tetap bisa dibuat." : "Masih di dalam anggaran.";
  return (
    <Bagian judul="Anggaran" testId="po-budget-panel">
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <Isian label="Dibebankan ke"><KNSelect data-testid="po-budget-dimension" className="field" value={dim}
          onValueChange={(v) => setFormData({ ...formData, budget_dimension: v, budget_key: "" })}
          options={[{ value: "account", label: "Akun" }, { value: "category", label: "Kategori beban" }]} /></Isian>
        <Isian label={dim === "account" ? "Akun" : "Kategori beban"}><KNSelect data-testid="po-budget-key" className="field" value={key} searchable
          onValueChange={(v) => setFormData({ ...formData, budget_dimension: dim, budget_key: v })} options={opts} /></Isian>
      </div>
      {check && (
        <div className={`notice-bar ${nada} mt-3`} data-testid="po-budget-check"><span>{kalimat}
          {check.has_budget
            ? ` ${check.label} (${check.key}): sisa ${formatCurrency(check.available)} dari ${formatCurrency(check.budget)}, sesudah PO ini ${formatCurrency(check.available_after)}${check.used_pct_after != null ? ` (terpakai ${formatDecimal(check.used_pct_after)}%)` : ""}.`
            : ` Belum ada anggaran untuk ${check.key} tahun ${check.year}. ${check.warning || ""}`}</span></div>
      )}
    </Bagian>
  );
}
