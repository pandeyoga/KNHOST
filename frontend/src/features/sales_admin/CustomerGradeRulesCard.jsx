import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { apiErrorText } from "../../utils/apiError";
import useDomainEnums from "../../hooks/useDomainEnums";
import Button from "../../components/Button";
import ErrorNotice from "../../components/ErrorNotice";
import FilterChips from "../../components/FilterChips";
import KNSelect from "../../components/KNSelect";
import { Kotak } from "../../components/Kotak";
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
      if (!x) setMsg("Belum ada aturan. Rekomendasi grade tidak ditampilkan untuk pelanggan ini.");
    }).catch((e) => setErr(apiErrorText(e, "Gagal memuat aturan.")));
  }, [cid]);

  const save = async () => {
    setBusy(true); setErr(""); setMsg("");
    try {
      await axios.put(`${API}/customers/${cid}/grade-rules`, rule);
      setMsg("Aturan grade tersimpan. Dipakai saat pesanan dibuat, diubah, dan saat rollnya dipilih atau diganti.");
    } catch (e) { setErr(apiErrorText(e, "Gagal menyimpan aturan.")); }
    finally { setBusy(false); }
  };

  return (
    <Kotak testId="grade-rules-card" judul="Aturan grade pelanggan" kelasIsi="grid gap-3 text-fs-13">
      <PelangganSelect testId="grade-rule-customer" value={cid} label="Pilih pelanggan…" wajib onSelect={(c) => setCid(c.id)}
        daftar={selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : undefined} />
      {cid && tertutup && <p className="text-fs-12 text-kn-text-2" data-testid="grade-rule-tertutup">Pelanggan ini sudah punya aturan, tetapi grade tidak tampil untuk akun Anda. Minta rekan yang boleh melihat grade untuk mengubahnya.</p>}
      {cid && !tertutup && (
        <>
          <div><p className="field-label">Grade paling rendah</p>
            <KNSelect data-testid="grade-rule-min" className="field w-full" value={rule.min_grade} aria-label="Grade minimum"
              onValueChange={(v) => { setRule((r) => ({ ...r, min_grade: v, preferred_grades: r.preferred_grades.filter((g) => !v || (gradeRank(g) ?? 99) <= (gradeRank(v) ?? 99)) })); }}
              options={[{ value: "", label: "Tanpa batas" }, ...GRADES.map((g) => ({ value: g, label: `${g} ke atas` }))]} />
            <p className="mt-1 text-fs-12 text-kn-text-2">Grade yang lebih tinggi boleh, yang lebih rendah ditolak. Tanpa batas berarti semua grade selain BS. Pesanan yang rollnya sudah dipegang tidak berubah.</p></div>
          <div><p className="field-label">Grade yang diutamakan</p>
            <FilterChips multiple className="chips-isian" ariaLabel="Grade yang diutamakan" chipTestId={(g) => `grade-rule-prefer-${g}`} value={rule.preferred_grades}
              onChange={(preferred_grades) => setRule((r) => ({ ...r, preferred_grades }))} options={GRADES.filter(meetsMin).map((g) => ({ key: g, label: g }))} /></div>
          <label className="flex items-center gap-2 max-sm:min-h-touch"><input type="checkbox" data-testid="grade-rule-accept-bs" checked={rule.accept_bs} onChange={(e) => setRule((r) => ({ ...r, accept_bs: e.target.checked }))} /> Pelanggan menerima BS dan boleh membeli lewat Pesanan BS</label>
          <label><span className="field-label">Catatan atau alasan (opsional)</span>
            <input data-testid="grade-rule-note" className="field w-full" value={rule.note} onChange={(e) => setRule((r) => ({ ...r, note: e.target.value }))} /></label>
          <Button jenis="utama" className="justify-center" testId="grade-rule-save" sibuk={busy} disabled={busy} onClick={save}>Simpan aturan</Button>
        </>
      )}
      {msg && <p className="text-fs-12 text-kn-success-text" role="status" data-testid="grade-rule-msg">{msg}</p>}
      <ErrorNotice message={err} testId="grade-rule-error" />
    </Kotak>
  );
}
