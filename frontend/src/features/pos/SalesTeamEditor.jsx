import { useEffect, useState } from "react";
import { Users, Plus, Trash2, Crown } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import KNSelect from "../../components/KNSelect";
import { can } from "../../config/roles";
import { permsOf } from "../desks/deskPerms";

/** K-5 — group sales bawaan 2 orang; split dibagi rata otomatis (50-50). G2-B (M31) — batas sebenarnya = pengaturan PT
 *  `sales.group_sales_max_members` dari `GET /api/sales-team/rules`; angka ini hanya cadangan sebelum aturan termuat. */
export const MAX_GROUP_SALES = 2;
export const TEKS_TANPA_IZIN_TIM = "Tim mengikuti pelanggan. Mengubah tim butuh akses 'Atur tim sales pesanan'.";

/** G2-B (KB-0, 11-D-01, M31) — aturan editor tim PT aktif: `{max_members, can_set_team}`. Sebelum termuat: batas cadangan
 *  dan izin dari sesi (`order.set_sales_team`); server tetap memakai tim pelanggan bila izin tidak dipegang. */
export function useSalesTeamRules(user, { aktif = true } = {}) {
  const [rules, setRules] = useState(() => ({
    max_members: MAX_GROUP_SALES, can_set_team: can(permsOf(user), "order", "set_sales_team"),
  }));
  useEffect(() => {
    if (!aktif) return undefined;
    let on = true;
    axios.get(`${API}/sales-team/rules`).then(({ data }) => {
      if (on && data) setRules((r) => ({ ...r, ...data }));
    }).catch(() => {});
    return () => { on = false; };
  }, [aktif]);
  return rules;
}
export const equalSplit = (team) => {
  const n = team.length; if (!n) return team;
  const share = Math.round((100 / n) * 100) / 100;
  return team.map((m, i) => ({ ...m, split_pct: i === n - 1 ? Math.round((100 - share * (n - 1)) * 100) / 100 : share }));
};

/** F-4c — Validasi sales_team di FE (mirror aturan backend). "" = valid (tidak dipakai). */
export function salesTeamError(team, max = MAX_GROUP_SALES) {
  const t = team || [];
  if (t.length === 0) return "";
  if (t.length > max) return `Group sales maksimal ${max} orang (1 PIC + ${Math.max(max - 1, 0)} co-sales).`;
  if (t.some((m) => !m.sales_id)) return "Pilih sales untuk setiap baris tim.";
  if (new Set(t.map((m) => m.sales_id)).size !== t.length) return "Sales tim tidak boleh duplikat.";
  if (t.some((m) => Number(m.split_pct) <= 0)) return "Setiap anggota harus punya split > 0%.";
  if (t.filter((m) => m.role === "pic").length !== 1) return "Harus ada tepat 1 PIC.";
  const total = Math.round(t.reduce((s, m) => s + Number(m.split_pct || 0), 0) * 100) / 100;
  if (Math.abs(total - 100) > 0.01) return `Total split harus 100% (saat ini ${total}%).`;
  return "";
}

/** Prefill tim sales di checkout dari default CUSTOMER (mirror resolve_customer_sales_team BE).
 *  Urutan: customer.sales_team → PIC tunggal dari assigned_sales_id → []. */
export function customerDefaultTeam(customer) {
  if (!customer) return [];
  const team = Array.isArray(customer.sales_team) ? customer.sales_team : [];
  if (team.length) {
    return team.map((m) => ({
      sales_id: m.sales_id || "", name: m.name || "",
      role: m.role === "pic" ? "pic" : "co", split_pct: Number(m.split_pct || 0),
    }));
  }
  if (customer.assigned_sales_id) {
    return [{ sales_id: customer.assigned_sales_id, name: customer.assigned_sales_name || "", role: "pic", split_pct: 100 }];
  }
  return [];
}

/** Tampilan hanya-baca tim pelanggan untuk pelaku tanpa izin "Atur tim sales pesanan" (G2-B, M31). */
function TimTerkunci({ members }) {
  return (
    <div data-testid="sales-team-locked" className="rounded-lg border border-kn-divider bg-kn-neutral-soft p-2.5 text-fs-12">
      {members.length ? (
        <ul className="space-y-0.5">
          {members.map((m, i) => (
            <li key={m.sales_id || i} data-testid={`sales-team-locked-${i}`} className="flex justify-between text-kn-text">
              <span>{m.name || "Sales"}{m.role === "pic" ? " (PIC)" : ""}</span>
              <span className="tabular-nums text-kn-text-2">{Number(m.split_pct || 0)}%</span>
            </li>
          ))}
        </ul>
      ) : <p className="text-kn-text-2">Pelanggan ini belum punya sales.</p>}
      <p className="mt-1.5 text-fs-12 text-kn-text-2">{TEKS_TANPA_IZIN_TIM}</p>
    </div>
  );
}

/** F-4c — Editor join/group sales: PIC + co-sales dengan split insentif custom. G2-B — `rules` (opsional, dari
 *  `useSalesTeamRules`): batas anggota PT dan izin mengatur tim; tanpa izin → tim pelanggan hanya-baca. */
export function SalesTeamEditor({ value = [], onChange, rules: rulesProp }) {
  const ownRules = useSalesTeamRules(null, { aktif: !rulesProp });
  const rules = rulesProp || ownRules;
  const maxMembers = Number(rules.max_members) || MAX_GROUP_SALES;
  const [enabled, setEnabled] = useState((value?.length || 0) > 0);
  const [reps, setReps] = useState([]);

  useEffect(() => {
    let on = true;
    axios.get(`${API}/sales-users`).then(({ data }) => { if (on) setReps(Array.isArray(data) ? data : []); }).catch(() => {});
    return () => { on = false; };
  }, []);

  const members = value || [];
  const err = salesTeamError(members, maxMembers);

  const emit = (next) => {
    if (next.length && !next.some((m) => m.role === "pic")) next[0].role = "pic";
    onChange(next);
  };

  const toggle = (on) => {
    setEnabled(on);
    onChange(on ? (members.length ? members : [{ sales_id: "", name: "", role: "pic", split_pct: 100 }]) : []);
  };
  const update = (i, patch) => {
    const next = members.map((m, idx) => (idx === i ? { ...m, ...patch } : { ...m }));
    if (patch.role === "pic") next.forEach((m, idx) => { if (idx !== i) m.role = "co"; });
    emit(next);
  };
  const setRep = (i, sid) => { const r = reps.find((x) => x.id === sid); update(i, { sales_id: sid, name: r?.name || "" }); };
  const addMember = () => { if (members.length >= maxMembers) return; emit(equalSplit([...members, { sales_id: "", name: "", role: "co", split_pct: 0 }])); };
  const removeMember = (i) => emit(equalSplit(members.filter((_, idx) => idx !== i)));

  const repOptions = reps.map((r) => ({ value: r.id, label: r.name }));

  if (!rules.can_set_team) return <TimTerkunci members={members} />;

  return (
    <div data-testid="sales-team-editor" className="rounded-lg border border-[#EFF0F2] bg-[#FAFBFC] p-2.5">
      <label className="flex items-center gap-2 text-[12px] font-semibold">
        <input type="checkbox" data-testid="sales-team-toggle" checked={enabled} onChange={(e) => toggle(e.target.checked)} />
        <Users size={14} className="text-[#0058CC]" /> Join / Group Sales (split insentif)
      </label>

      {enabled && (
        <div className="mt-2.5 space-y-2">
          {members.map((m, i) => (
            <div key={i} data-testid={`sales-team-row-${i}`} className="flex items-center gap-1.5">
              <div className="flex-1">
                <KNSelect
                  data-testid={`sales-team-rep-${i}`}
                  className="field py-1.5 text-[12px]"
                  value={m.sales_id || ""}
                  onValueChange={(sid) => setRep(i, sid)}
                  placeholder="Pilih sales"
                  options={[{ value: "", label: "Pilih sales" }, ...repOptions]}
                />
              </div>
              <button
                type="button"
                data-testid={`sales-team-pic-${i}`}
                onClick={() => update(i, { role: "pic" })}
                className={`flex items-center gap-1 rounded-md border px-2 py-1.5 text-[11px] font-semibold ${m.role === "pic" ? "border-[#0058CC] bg-[#0058CC] text-white" : "border-[#E5E5EA] text-[#6B6B73]"}`}
                title="Jadikan PIC"
              >
                <Crown size={11} /> {m.role === "pic" ? "PIC" : "co"}
              </button>
              <div className="flex items-center rounded-md border border-[#E5E5EA] px-1">
                <input
                  type="number" min="0" max="100"
                  data-testid={`sales-team-split-${i}`}
                  value={m.split_pct}
                  onChange={(e) => update(i, { split_pct: Number(e.target.value) })}
                  className="w-12 bg-transparent py-1 text-right text-[12px] tabular-nums outline-none"
                />
                <span className="pr-1 text-[11px] text-[#8E8E93]">%</span>
              </div>
              <button type="button" data-testid={`sales-team-remove-${i}`} onClick={() => removeMember(i)} className="icon-button px-1.5 text-[#C0392B]" aria-label="Hapus anggota"><Trash2 size={13} /></button>
            </div>
          ))}
          {members.length < maxMembers ? (
            <button type="button" data-testid="sales-team-add" onClick={addMember} className="secondary-button w-full justify-center py-1.5 text-[11.5px]">
              <Plus size={12} /> Tambah Co-Sales (split otomatis 50-50)
            </button>
          ) : (
            <p data-testid="sales-team-max-note" className="text-[10.5px] text-[#8E8E93]">Maksimal {maxMembers} orang per group sales. Split dibagi rata 50-50; ubah angka bila perlu.</p>
          )}
          <div className="flex items-center justify-between text-[11.5px]">
            <span className="text-[#6B6B73]">Total split</span>
            <span data-testid="sales-team-total" className={`font-bold tabular-nums ${err ? "text-[#C0392B]" : "text-[#126E2C]"}`}>
              {Math.round(members.reduce((s, m) => s + Number(m.split_pct || 0), 0) * 100) / 100}%
            </span>
          </div>
          {err && <p data-testid="sales-team-error" className="text-[11px] text-[#C0392B]">{err}</p>}
        </div>
      )}
    </div>
  );
}
