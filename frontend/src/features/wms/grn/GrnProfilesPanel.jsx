/**
 * GrnProfilesPanel — tab "Baca surat jalan otomatis": kebiasaan surat jalan tiap mitra, dipelajari dari surat jalan yang
 * sudah dicek dan ditutup, bisa dibetulkan admin (`PATCH /goods-receipts/dn-profiles/:id`, tiap ubahan langsung tersimpan).
 * G7-L6 — satu baris per mitra; isian dibuka di jendela (dulu satu kartu berisi semua isian per mitra).
 */
import { useEffect, useState } from "react";
import { Pencil, Plus, X } from "lucide-react";
import Button, { IconButton } from "../../../components/Button";
import EntityBadge from "../../../components/EntityBadge";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import { KNSelect } from "../../../components/KNSelect";
import { HelpTip } from "../../../components/ListPageParts";
import ListToolbar from "../../../components/ListToolbar";
import ResponsiveTable from "../../../components/ResponsiveTable";
import SearchInput from "../../../components/SearchInput";
import useListSearch from "../../../hooks/useListSearch";
import { errText, grnApi } from "./grnApi";
import { LOCALE_LABEL } from "./GrnOcrBits";
import { formatDecimal } from "../../../utils/formatters";

const LOCALE_OPTIONS = [{ value: "unknown", label: "Otomatis, dipelajari dari surat jalan" }, { value: "id", label: "Indonesia: 1.250,00" }, { value: "en", label: "Inggris: 1,250.00" }];
const BANTUAN = "Sistem mempelajari cara menulis angka, nama lain pengirim, dan barang yang sering dikirim tiap mitra dari surat "
  + "jalan yang sudah dicek. Hasil baca tetap wajib dicek orang.";
const jenisMitra = (p) => (p.partner_type === "makloon" ? "Makloon" : "Pemasok");
const ketepatan = (p) => (p.ocr_accuracy_pct == null ? "Belum dinilai" : `${formatDecimal(p.ocr_accuracy_pct)}%`);

/** Satu mitra bisa punya profil di beberapa PT. */
const berkunci = (r) => ({ ...r, kunci: `${r.entity_id || ""}|${r.partner_id}` });

function Judul({ children }) { return <h4 className="cfg-section-title">{children}</h4>; }

function IsiProfil({ p, notes, setNotes, alias, setAlias, onPatch }) {
  const id = p.partner_id;
  return (
    <div className="grid gap-4">
      <section>
        <Judul>Cara menulis angka</Judul>
        <KNSelect data-testid={`grn-profile-locale-${id}`} value={p.locale_locked ? p.number_locale : "unknown"} aria-label="Cara menulis angka"
          onValueChange={(v) => onPatch(id, { number_locale: v })} options={LOCALE_OPTIONS} searchable={false} />
        <p data-testid={`grn-profile-active-locale-${id}`} className="mt-1 text-fs-12 text-kn-text-2">
          Dipakai sekarang: {LOCALE_LABEL[p.active_locale]}{p.locale_locked ? ", ditetapkan admin"
            : `. Terbaca cara Indonesia ${p.locale_votes.id} kali, cara Inggris ${p.locale_votes.en} kali${p.confirmed_count < 3 ? "; dipakai otomatis sesudah 3 surat jalan" : ""}`}.
        </p>
      </section>
      <section>
        <Judul>Nama lain di surat jalan</Judul>
        <div className="flex flex-wrap items-center gap-2">
          {p.aliases.map((a) => (
            <span key={a} data-testid={`grn-profile-alias-${id}-${a}`} className="badge-muted inline-flex items-center gap-1">
              {a}<button type="button" aria-label={`Hapus nama lain ${a}`} data-testid={`grn-profile-alias-remove-${id}-${a}`} onClick={() => onPatch(id, { remove_alias: a })}><X size={12} /></button>
            </span>
          ))}
          <input data-testid={`grn-profile-alias-input-${id}`} className="field max-w-[220px]" placeholder="Tambah nama lain" aria-label="Tambah nama lain" value={alias} onChange={(e) => setAlias(e.target.value)} />
          <Button kecil icon={Plus} testId={`grn-profile-alias-add-${id}`} disabled={!alias.trim()}
            onClick={async () => { if (await onPatch(id, { add_alias: alias })) setAlias(""); }}>Tambah</Button>
        </div>
      </section>
      <section data-testid={`grn-profile-learned-${id}`}>
        <Judul>Petunjuk membaca surat jalan mitra ini</Judul>
        <textarea data-testid={`grn-profile-notes-${id}`} rows={3} className="field" value={notes} onChange={(e) => setNotes(e.target.value)} aria-label="Petunjuk membaca"
          placeholder={'mis. Nomor PO ditulis dalam kurung di kolom keterangan. Jumlah kirim di kolom "A/Pjg" (yard).'} />
        {(p.corrections || []).length ? (
          <ul className="mt-2 grid gap-1 text-fs-13" data-testid={`grn-profile-corrections-${id}`}>
            {p.corrections.map((c, i) => <li key={i}>{c.field}: <span className="text-kn-danger-text line-through">{c.ocr}</span>, seharusnya <b>{c.final}</b> <span className="text-kn-text-2">({c.grn_number})</span></li>)}
          </ul>
        ) : <p className="mt-1 text-fs-12 text-kn-text-2">Belum ada koreksi. Koreksi terkumpul saat kedatangan ditutup atau dijadikan contoh uji.</p>}
      </section>
      <section>
        <Judul>Barang yang dikenali ({p.item_map.length})</Judul>
        {p.item_map.length ? (
          <ul className="cfg-rows">
            {p.item_map.map((it) => (
              <li key={it.key} data-testid={`grn-profile-item-${id}-${it.product_id}`} className="flex items-center gap-2 px-3 py-1.5 text-fs-13">
                <span className="min-w-0 flex-1">Tertulis “{it.text}”, dicatat sebagai <b>{it.product_name}</b> <span className="text-kn-text-2">({it.count} kali)</span></span>
                <IconButton kecil icon={X} label={`Lupakan ${it.text}`} testId={`grn-profile-item-remove-${id}-${it.product_id}`} onClick={() => onPatch(id, { remove_item_key: it.key })} />
              </li>
            ))}
          </ul>
        ) : <p className="text-fs-12 text-kn-text-2">Belum ada. Dipelajari dari baris yang dicek saat kedatangan ditutup.</p>}
      </section>
    </div>
  );
}

export default function GrnProfilesPanel() {
  const [rows, setRows] = useState(null);
  const [err, setErr] = useState("");
  const [bukaId, setBukaId] = useState("");
  const [notes, setNotes] = useState("");
  const [alias, setAlias] = useState("");
  const [busy, setBusy] = useState(false);
  const [formErr, setFormErr] = useState("");
  const muat = () => grnApi.profiles().then((r) => { setRows(r.map(berkunci)); setErr(""); }).catch((e) => { setRows((r) => r || []); setErr(errText(e)); });
  useEffect(() => { muat(); }, []);
  const srch = useListSearch(rows || [], ["partner_name", "partner_id"], { testId: "grn-profiles" });
  const p = (rows || []).find((r) => r.kunci === bukaId);
  const banyakPt = new Set((rows || []).map((r) => r.entity_id).filter(Boolean)).size > 1;   // orang gudang: profil semua PT di gudangnya
  const buka = (r) => { setFormErr(""); setNotes(r.format_notes || ""); setAlias(""); setBukaId(r.kunci); };
  const onPatch = async (id, body) => {
    setFormErr("");
    try {
      const baru = berkunci(await grnApi.patchProfile(id, body, p.entity_id));
      setRows((r) => r.map((x) => (x.kunci === p.kunci ? baru : x)));
      return true;
    } catch (e) { setFormErr(errText(e)); return false; }
  };
  const simpan = async () => { setBusy(true); if (await onPatch(p.partner_id, { format_notes: notes })) setBukaId(""); setBusy(false); };
  const catatanBeda = !!p && notes !== (p.format_notes || "");
  const kolom = [
    { key: "partner_name", header: "Mitra", mobile: "title", render: (r) => <span className="font-semibold">{r.partner_name || "Mitra tanpa nama"}</span> },
    ...(banyakPt ? [{ key: "entity_id", header: "PT", mobile: "field", render: (r) => <EntityBadge entityId={r.entity_id} /> }] : []),
    { key: "partner_type", header: "Jenis", mobile: "subtitle", render: jenisMitra },
    { key: "confirmed_count", header: "Surat jalan dicek", align: "right", mobile: "field" },
    { key: "ocr_accuracy_pct", header: "Ketepatan baca", align: "right", mobile: "amount",
      render: (r) => <span data-testid={`grn-profile-accuracy-${r.partner_id}`}
        title={`${r.ocr_lines_corrected} dari ${r.ocr_lines_total} baris dikoreksi`}>{ketepatan(r)}</span> },
    { key: "active_locale", header: "Cara menulis angka", mobile: "field", render: (r) => LOCALE_LABEL[r.active_locale] },
    { key: "last_grn_number", header: "Kedatangan terakhir", mobile: "field", render: (r) => r.last_grn_number || "Belum ada" },
  ];
  return (
    <div data-testid="grn-profiles">
      <ErrorNotice message={err} onRetry={muat} testId="grn-profiles-error" />
      <ListToolbar testId="grn-profiles-bilah" count={rows ? `${srch.shown.length} mitra` : ""}>
        <SearchInput value={srch.q} onChange={srch.setQ} placeholder="Cari mitra" testId="grn-profiles-search" />
        <HelpTip text={BANTUAN} testId="grn-profiles-help" label="Tentang baca surat jalan otomatis" />
      </ListToolbar>
      <ResponsiveTable testId="grn-profile" rows={srch.pageRows} rowKey="kunci" columns={kolom} loading={!rows} what="mitra"
        rowTestId={(r) => `grn-profile-${r.partner_id}`} onRowClick={buka} activeKey={bukaId}
        actions={(r) => <Button kecil icon={Pencil} testId={`grn-profile-open-${r.partner_id}`} onClick={() => buka(r)}>Atur</Button>}
        filtered={!!srch.q.trim()} onReset={() => srch.setQ("")} footer={srch.pager}
        empty={srch.q.trim() ? null : <span data-testid="grn-profiles-empty">Belum ada mitra yang dikenali. Mitra muncul sesudah kedatangan pertamanya ditutup.</span>} />
      <FormModal open={!!p} onClose={() => setBukaId("")} size="md" testId="grn-profile-form" title={p?.partner_name || ""}
        subtitle={p ? `${jenisMitra(p)}, ${p.confirmed_count} surat jalan dicek, ketepatan baca ${ketepatan(p).toLowerCase()}` : ""}
        onSubmit={simpan} busy={busy} error={formErr} dirty={catatanBeda || !!alias.trim()} submitDisabled={!catatanBeda}
        submitLabel="Simpan petunjuk" submitTestId={p ? `grn-profile-notes-save-${p.partner_id}` : undefined}>
        {p ? <IsiProfil p={p} notes={notes} setNotes={setNotes} alias={alias} setAlias={setAlias} onPatch={onPatch} /> : null}
      </FormModal>
    </div>
  );
}
