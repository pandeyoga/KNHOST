/**
 * SampleSendModal — mode "send": kirim permintaan ke beberapa supplier × beberapa JENIS (round 1 per kombinasi);
 * mode "round": buka round berikutnya untuk satu supplier pada SATU jenis setelah hasil `revisi`
 * (melewati `rnd.max_rounds` wajib alasan — server yang menegakkan; kuota per supplier × jenis).
 */
import KNDatePicker from "@/components/KNDatePicker";
import { useEffect, useMemo, useState } from "react";
import { SearchInput } from "../../components/ListPageParts";
import FormModal from "../../components/FormModal";
import axios, { API } from "@/services/apiClient";
import { errMsg } from "./rndMeta";
import { Field, Footer, Hint } from "./RndField";
import { roundTypeOf, sampleTypesOf, typeLabel } from "./sampleTypeMeta";
import { isGroupEntityPartner } from "../../components/GroupEntityBadge";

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
      .catch((e) => setErr(errMsg(e, "Daftar pemasok dan mitra belum bisa dimuat.")));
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
    <FormModal open onClose={onClose} size="md" testId="sample-send-modal" error={err || error}
      title={isSend ? "Kirim ke pemasok" : `Buka ronde ${nextNo}`}
      subtitle={isSend ? sample?.number : `${typeLabel(typeCode, types)}, ${participant?.supplier_name || ""}, ${sample?.number}`}
      footer={<Footer onClose={onClose} onConfirm={confirm} busy={busy} disabled={disabled} testId="sample-send-confirm" confirmLabel={isSend ? "Kirim" : `Buka ronde ${nextNo}`} />}>
      <div className="grid gap-4">
        {isSend ? (
          <>
            {kinds.length > 1 && (
              <div>
                <span className="field-label">Jenis yang dikirim sekarang</span>
                <div className="flex flex-wrap gap-x-5" data-testid="sample-send-types">
                  {kinds.map((c) => (
                    <label key={c} className="inline-flex min-h-touch cursor-pointer items-center gap-2 text-fs-14 sm:min-h-0">
                      <input type="checkbox" className="h-4 w-4 accent-kn-action" checked={pickedTypes.includes(c)} onChange={() => toggleType(c)} data-testid={`sample-send-type-${c}`} />{typeLabel(c, types)}
                    </label>
                  ))}
                </div>
              </div>
            )}
            <div>
              <SearchInput value={q} onChange={setQ} placeholder="Cari pemasok atau mitra makloon" testId="sample-send-search" />
              <div className="mt-2 max-h-[240px] divide-y divide-kn-row overflow-y-auto rounded-md border border-kn-divider" data-testid="sample-send-supplier-list">
                {filtered.length === 0 && <p className="px-3 py-4 text-fs-14 text-kn-text-2">Tidak ada pemasok atau mitra yang cocok.</p>}
                {filtered.map((s) => {
                  // UAT 24 Okt (audit UI tahap 2) — G5-47: badan usaha grup tidak dipilih sebagai pemasok sample.
                  const group = isGroupEntityPartner(s);
                  const partial = pickedTypes.filter((t) => covered.has(`${s.id}|${t}`)).length;
                  const done = group || (pickedTypes.length > 0 && partial === pickedTypes.length);
                  const ket = [s.kind_label, s.city, group ? "badan usaha grup, tidak bisa dipilih" : done ? "sudah dikirimi" : partial > 0 ? `${partial} jenis sudah berjalan` : ""].filter(Boolean).join(", ");
                  return (
                    <label key={s.id} className={`flex min-h-touch items-center gap-3 px-3 py-1.5 ${done ? "text-kn-text-2" : "cursor-pointer hover:bg-kn-neutral-soft"}`}>
                      <input type="checkbox" className="h-4 w-4 shrink-0 accent-kn-action" checked={picked.includes(s.id)} disabled={done} onChange={() => toggle(s.id)} data-testid={`sample-send-supplier-${s.id}`} />
                      <span className="min-w-0"><span className="block truncate text-fs-14 font-semibold">{s.name}</span><span className="block truncate text-fs-12 text-kn-text-2">{ket || s.code || ""}</span></span>
                    </label>
                  );
                })}
              </div>
              <p className="mt-1.5 text-fs-12 text-kn-text-2" data-testid="sample-send-count">
                {newRounds > 0 ? `${newRounds} ronde pertama dibuka: ${picked.length} pemasok, ${pickedTypes.length} jenis.` : "Pilih lebih dari satu pemasok bila hasilnya ingin dibandingkan."}
              </p>
            </div>
          </>
        ) : overLimit ? (
          <Hint tone="warn" testId="sample-round-limit-note">Batasnya {maxRounds} ronde untuk tiap jenis. Ronde tambahan hanya bisa dibuka manajer dan alasannya wajib.</Hint>
        ) : <p className="text-fs-14 text-kn-text-2" data-testid="sample-round-limit-note">Ronde ke-{nextNo} dari paling banyak {maxRounds} untuk jenis ini.</p>}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <Field label="Tenggat">
            <KNDatePicker data-testid="sample-send-due" value={due} onChange={setDue} />
            <span className="mt-1 block text-fs-12 text-kn-text-2">Kosong berarti {policy?.round_sla_days || 7} hari lagi.</span>
          </Field>
          <Field label="Catatan untuk pemasok"><input className="field" data-testid="sample-send-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Contoh: kirim contoh kain 3 meter" /></Field>
        </div>
        {!isSend && <Field label={overLimit ? "Alasan ronde tambahan" : "Alasan"}><input className="field" data-testid="sample-round-reason" value={reason} onChange={(e) => setReason(e.target.value)} placeholder={overLimit ? "Contoh: pelanggan minta warna sedikit lebih muda" : "Boleh kosong"} /></Field>}
      </div>
    </FormModal>
  );
}
