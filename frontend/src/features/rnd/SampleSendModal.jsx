/**
 * SampleSendModal — mode "send": kirim permintaan ke beberapa supplier × beberapa JENIS (round 1 per kombinasi);
 * mode "round": buka round berikutnya untuk satu supplier pada SATU jenis setelah hasil `revisi`
 * (melewati `rnd.max_rounds` wajib alasan — server yang menegakkan; kuota per supplier × jenis).
 */
import KNDatePicker from "@/components/KNDatePicker";
import { useEffect, useMemo, useState } from "react";
import { Plus, Search, Send } from "lucide-react";
import FormModal from "../../components/FormModal";
import axios, { API } from "@/services/apiClient";
import { errMsg } from "./rndMeta";
import { Field, Footer, Hint } from "./RndField";
import { roundTypeOf, sampleTypesOf, typeLabel } from "./sampleTypeMeta";
import GroupEntityBadge, { isGroupEntityPartner } from "../../components/GroupEntityBadge";

// MP-T3 — tujuan kirim = pemasok + mitra makloon yang mengerjakan proses jenis sample (labdip → celup, proofing →
// printing). Dibaca dari R&D (izin rnd.submit), bukan /suppliers, sehingga tidak butuh izin supplier.view.
const listPartners = (sampleId) => axios.get(`${API}/rnd/samples/${sampleId}/partner-options`).then((r) => r.data);

export default function SampleSendModal({ mode = "send", sample, participant, typeCode, types, policy, onClose, onConfirm, busy, error = "" }) {
  const [suppliers, setSuppliers] = useState([]);
  const [picked, setPicked] = useState([]);
  const [q, setQ] = useState("");
  const [due, setDue] = useState("");
  const [note, setNote] = useState("");
  const [reason, setReason] = useState("");
  const [err, setErr] = useState("");
  const isSend = mode === "send";
  const kinds = useMemo(() => sampleTypesOf(sample), [sample]);
  const [pickedTypes, setPickedTypes] = useState(kinds);
  useEffect(() => { setPickedTypes(kinds); }, [kinds.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    if (!isSend) return;
    listPartners(sample?.id).then((r) => setSuppliers(Array.isArray(r) ? r : r?.items || []))
      .catch((e) => setErr(errMsg(e, "Gagal memuat daftar pemasok & mitra.")));
  }, [isSend, sample?.id]);

  const covered = useMemo(() => {
    const set = new Set();
    (sample?.rounds || []).forEach((r) => set.add(`${r.supplier_id}|${roundTypeOf(r, sample)}`));
    return set;
  }, [sample]);
  const filtered = useMemo(() => {
    const term = q.trim().toLowerCase();
    return suppliers.filter((s) => !term || `${s.name || ""}${s.code || ""}${s.city || ""}`.toLowerCase().includes(term));
  }, [suppliers, q]);
  const toggle = (id) => setPicked((p) => (p.includes(id) ? p.filter((x) => x !== id) : [...p, id]));
  const toggleType = (c) => setPickedTypes((p) => (p.includes(c) ? p.filter((x) => x !== c) : [...p, c]));

  const roundsOfPartner = (sample?.rounds || []).filter((r) => r.supplier_id === participant?.supplier_id && roundTypeOf(r, sample) === typeCode);
  const nextNo = roundsOfPartner.length + 1;
  const maxRounds = Number(policy?.max_rounds || 3);
  const overLimit = nextNo > maxRounds;
  const newRounds = picked.reduce((acc, sid) => acc + pickedTypes.filter((t) => !covered.has(`${sid}|${t}`)).length, 0);

  const disabled = isSend ? (picked.length === 0 || pickedTypes.length === 0) : (overLimit && !reason.trim());
  const confirm = () => (isSend
    ? onConfirm({ supplier_ids: picked, type_codes: pickedTypes, due_date: due, note })
    : onConfirm({ supplier_id: participant?.supplier_id, type_code: typeCode, due_date: due, note, reason }));

  return (
    <FormModal open onClose={onClose} size="md" testId="sample-send-modal" icon={isSend ? Send : Plus} error={err || error}
      title={isSend ? "Kirim Permintaan ke Supplier" : `Buka ronde ${nextNo} · ${typeLabel(typeCode, types)}`}
      subtitle={isSend ? `${sample?.number} · ronde 1 dibuka untuk tiap supplier × jenis` : `${participant?.supplier_name || ""} · ${sample?.number}`}
      footer={<Footer onClose={onClose} onConfirm={confirm} busy={busy} disabled={disabled} icon={isSend ? Send : Plus} testId="sample-send-confirm"
        confirmLabel={isSend ? `Kirim · ${newRounds} ronde` : `Buka ronde ${nextNo}`} />}>
      <div className="grid gap-3">
        {isSend ? (
          <>
            <Hint>Pilih <b>lebih dari satu supplier</b> bila ingin membandingkan hasil, dan <b>jenis mana saja</b> yang dikirim sekarang. Setiap kombinasi supplier × jenis mendapat ronde 1 sendiri dengan tenggat yang sama. Badan usaha grup (berlencana “Entitas grup”) tidak bisa dipilih.</Hint>
            <div>
              <p className="mb-1 text-fs-12 font-semibold text-kn-text-2">Jenis yang dikirim sekarang</p>
              <div className="flex flex-wrap gap-1.5" data-testid="sample-send-types">
                {kinds.map((c) => {
                  const on = pickedTypes.includes(c);
                  return (
                    <button key={c} type="button" onClick={() => toggleType(c)} data-testid={`sample-send-type-${c}`}
                      className={`rounded-full border px-3 py-1 text-fs-12 font-medium transition-colors ${on ? "border-kn-action bg-kn-action text-white" : "border-kn-divider bg-white text-kn-neutral hover:border-kn-action"}`}>
                      {typeLabel(c, types)}
                    </button>
                  );
                })}
              </div>
            </div>
            <div>
              <p className="mb-1 text-fs-12 font-semibold text-kn-text-2">Supplier tujuan *</p>
              <div className="relative">
                <Search size={14} className="absolute left-2.5 top-1/2 -translate-y-1/2 text-kn-text-2" />
                <input className="field !pl-8" data-testid="sample-send-search" value={q} onChange={(e) => setQ(e.target.value)} placeholder="Cari pemasok atau mitra makloon…" />
              </div>
              <div className="mt-1.5 max-h-[240px] divide-y divide-kn-divider overflow-y-auto rounded-lg border border-kn-divider" data-testid="sample-send-supplier-list">
                {filtered.length === 0 && <p className="px-3 py-6 text-center text-fs-12 text-kn-text-2">Tidak ada pemasok atau mitra yang cocok.</p>}
                {filtered.map((s) => {
                  // UAT 24 Okt (audit UI tahap 2) — G5-47: badan usaha grup tidak dipilih sebagai supplier sample
                  // (dulu "PT Uji Provisioning …" tampil seperti supplier biasa; di Buat RFQ dikunci berlencana).
                  const group = isGroupEntityPartner(s);
                  const done = group || (pickedTypes.length > 0 && pickedTypes.every((t) => covered.has(`${s.id}|${t}`)));
                  const on = picked.includes(s.id);
                  const partial = pickedTypes.filter((t) => covered.has(`${s.id}|${t}`)).length;
                  return (
                    <button key={s.id} type="button" disabled={done} data-testid={`sample-send-supplier-${s.id}`} onClick={() => toggle(s.id)}
                      className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left ${done ? "cursor-not-allowed bg-kn-neutral-soft opacity-60" : on ? "bg-kn-action-soft" : "hover:bg-kn-neutral-soft"}`}>
                      <span className="min-w-0">
                        <span className="flex min-w-0 items-center gap-1"><span className="truncate text-fs-12 font-semibold">{s.name}</span><GroupEntityBadge partner={s} /></span>
                        <span className="block truncate text-fs-12 text-kn-text-2">{s.kind_label ? `${s.kind_label} · ` : ""}{s.code || "—"}{s.city ? ` · ${s.city}` : ""}{!done && partial > 0 ? ` · ${partial} jenis sudah berjalan` : ""}</span>
                      </span>
                      <span className={`shrink-0 rounded-full border px-2 py-0.5 text-fs-12 font-bold ${done ? "border-kn-divider text-kn-text-2" : on ? "border-kn-action bg-kn-action text-white" : "border-kn-divider text-kn-text-2"}`}>
                        {group ? "tidak bisa dipilih" : done ? "sudah semua jenis" : on ? "dipilih" : "pilih"}
                      </span>
                    </button>
                  );
                })}
              </div>
              <p className="mt-1.5 text-fs-12 text-kn-text-2" data-testid="sample-send-count">
                {picked.length} supplier × {pickedTypes.length} jenis → <b>{newRounds} ronde baru</b> akan dibuka.
              </p>
            </div>
          </>
        ) : (
          <Hint tone={overLimit ? "warn" : "info"} testId="sample-round-limit-note">
            {overLimit
              ? <>Ronde {nextNo} jenis <b>{typeLabel(typeCode, types)}</b> MELEWATI batas {maxRounds} iterasi. Hanya manager/admin yang boleh membukanya dan alasan tertulis WAJIB (batas diubah di Pusat Pengaturan → R&amp;D &amp; Desain).</>
              : <>Ronde {nextNo} dari batas {maxRounds} iterasi untuk jenis <b>{typeLabel(typeCode, types)}</b>. Kuota dihitung per jenis — perbaikan warna tidak menghabiskan kuota perbaikan handfeel.</>}
          </Hint>
        )}
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <Field label={`Tenggat ronde (kosong = SLA ${policy?.round_sla_days || 7} hari)`}>
            <KNDatePicker data-testid="sample-send-due" value={due} onChange={setDue} />
          </Field>
          <Field label="Catatan untuk supplier">
            <input className="field" data-testid="sample-send-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="mis. kirim swatch 3 meter" />
          </Field>
        </div>
        {!isSend && (
          <Field label={`Alasan ronde tambahan${overLimit ? " *" : " (opsional)"}`}>
            <input className="field" data-testid="sample-round-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder="mis. pelanggan minta warna sedikit lebih muda" />
          </Field>
        )}
      </div>
    </FormModal>
  );
}
