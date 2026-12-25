import { useEffect, useState } from "react";
import { Award, Check, Loader2 } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import useDomainEnums from "../../hooks/useDomainEnums";
import KNSelect from "../../components/KNSelect";
import PelangganSelect from "../crm/picker/PelangganSelect";

/** P04 IMP-11 / DEC-04 — form aturan grade per pelanggan (belum ada data; diisi Admin Sales). */
export default function CustomerGradeRulesCard({ selectedEntity = "all" }) {
  const [cid, setCid] = useState("");
  const [rule, setRule] = useState({ min_grade: "", preferred_grades: [], accept_bs: false, note: "" });
  const { options, gradeRank } = useDomainEnums();
  const GRADES = options("grade").map((o) => o.value).filter((g) => g !== "BS");
  const meetsMin = (g) => !rule.min_grade || (gradeRank(g) ?? 99) <= (gradeRank(rule.min_grade) ?? 99);
  const [tertutup, setTertutup] = useState(false);   // G2-D — grade tidak tampil untuk akun ini: aturan tersimpan hanya dibaca
  const [msg, setMsg] = useState("");
  const [err, setErr] = useState("");
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!cid) return;
    setMsg(""); setErr("");
    axios.get(`${API}/customers/${cid}/grade-rules`).then((r) => {
      const x = r.data?.rule;
      setTertutup(Boolean(x) && !("min_grade" in x));
      setRule({ min_grade: x?.min_grade || "", preferred_grades: x?.preferred_grades || [],
                accept_bs: !!x?.accept_bs, note: x?.note || "" });
      if (!x) setMsg("Belum ada aturan — rekomendasi grade tidak ditampilkan untuk pelanggan ini.");
    }).catch((e) => setErr(apiErrorText(e, "Gagal memuat aturan.")));
  }, [cid]);

  const toggle = (field, g) => setRule((r) => {
    const cur = r[field];
    const next = cur.includes(g) ? cur.filter((x) => x !== g) : [...cur, g];
    const out = { ...r, [field]: next };
    return out;
  });

  const save = async () => {
    setBusy(true); setErr(""); setMsg("");
    try {
      await axios.put(`${API}/customers/${cid}/grade-rules`, rule);
      setMsg("Aturan grade tersimpan — dipakai saat Ganti Roll & rekomendasi grade.");
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan aturan.")); }
    finally { setBusy(false); }
  };

  const chip = (field, g) => {
    const on = rule[field].includes(g);
    return (
      <button key={g} type="button" data-testid={`grade-rule-prefer-${g}`} onClick={() => toggle(field, g)}
        className={`rounded-full px-2.5 py-0.5 text-fs-12 font-semibold transition-colors ${on ? "bg-kn-action text-white" : "bg-kn-neutral-soft text-kn-text hover:bg-kn-divider"}`}>{g}</button>
    );
  };

  return (
    <section className="section-card" data-testid="grade-rules-card">
      <div className="section-head"><div className="flex items-center gap-2"><Award size={15} className="text-kn-action" /><h2>Aturan Grade Pelanggan</h2></div></div>
      <div className="grid gap-2.5 p-3 text-fs-12">
        <PelangganSelect testId="grade-rule-customer" value={cid} label="Pilih pelanggan…" wajib onSelect={(c) => setCid(c.id)}
          daftar={selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : undefined} />
        {cid && tertutup && <p className="text-fs-12 text-kn-text-2" data-testid="grade-rule-tertutup">Pelanggan ini sudah punya aturan, tetapi grade tidak tampil untuk akun Anda. Minta rekan yang boleh melihat grade untuk mengubahnya.</p>}
        {cid && !tertutup && (
          <>
            <div><p className="mb-1 font-semibold">Minimum grade <span className="font-normal text-kn-text-2">(grade lebih tinggi boleh; lebih rendah ditolak · kosong = semua non-BS)</span></p>
              <KNSelect data-testid="grade-rule-min" className="input" value={rule.min_grade} aria-label="Grade minimum"
                onValueChange={(v) => { setRule((r) => ({ ...r, min_grade: v, preferred_grades: r.preferred_grades.filter((g) => !v || (gradeRank(g) ?? 99) <= (gradeRank(v) ?? 99)) })); }}
                options={[{ value: "", label: "— tanpa minimum —" }, ...GRADES.map((g) => ({ value: g, label: `${g} ke atas` }))]} /></div>
            <div><p className="mb-1 font-semibold">Prioritas rekomendasi</p>
              <div className="flex flex-wrap gap-1.5">{GRADES.filter(meetsMin).map((g) => chip("preferred_grades", g))}</div></div>
            <label className="flex items-center gap-2"><input type="checkbox" data-testid="grade-rule-accept-bs" checked={rule.accept_bs} onChange={(e) => setRule((r) => ({ ...r, accept_bs: e.target.checked }))} /> Pelanggan menerima BS — boleh membeli lewat Pesanan BS</label>
            <input data-testid="grade-rule-note" className="input" placeholder="Catatan (opsional)" value={rule.note} onChange={(e) => setRule((r) => ({ ...r, note: e.target.value }))} />
            <button type="button" data-testid="grade-rule-save" disabled={busy} onClick={save} className="primary-button justify-center py-1.5 text-fs-12 disabled:opacity-50">
              {busy ? <Loader2 size={13} className="animate-spin" /> : <Check size={13} />} Simpan Aturan
            </button>
          </>
        )}
        {msg && <p className="text-fs-12 text-kn-success-text" data-testid="grade-rule-msg">{msg}</p>}
        {err && <p className="text-fs-12 text-kn-danger-text" data-testid="grade-rule-error">{err}</p>}
      </div>
    </section>
  );
}
