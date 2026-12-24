/**
 * DivisionsView — Pengaturan › Pengguna & Hak Akses › Tim R&D (G7-L6; PS-17, keputusan pemilik D-13).
 *
 * Menempatkan tiap orang R&D ke SATU divisi. Klik baris membuka penempatannya; tanpa izin `rnd.manage_org` isinya hanya
 * dibaca. Penempatan hanya menata tim (baris KPI dan jenjang persetujuan R&D); menu dan hak akses tidak berubah.
 *
 * Siapa yang menyetujui tiap tahap ada di Pengaturan › Persetujuan › Aturan Persetujuan (dulu layar "Persetujuan R&D").
 * Orang yang tidak bisa membuka layar itu tetap melihat tabel penyetujunya di sini, di bawah daftar.
 */
import { useCallback, useEffect, useMemo, useState } from "react";
import { RefreshCw } from "lucide-react";
import { IconButton } from "../../components/Button";
import DetailPopup from "../../components/DetailPopup";
import FilterSelect from "../../components/FilterSelect";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import LinkCard from "../../components/LinkCard";
import { HelpTip } from "../../components/ListPageParts";
import ListToolbar from "../../components/ListToolbar";
import OkNotice from "../../components/OkNotice";
import ResponsiveTable from "../../components/ResponsiveTable";
import SearchInput from "../../components/SearchInput";
import useListSearch from "@/hooks/useListSearch";
import { useAppNav } from "../../context/AppNavContext";
import { errMsg } from "../rnd/rndMeta";
import { approvalMatrix } from "../approvals/approvalsMatrixApi";
import { listDivisionMembers, listDivisions, setMemberDivision } from "./designerApi";
import { can, roleLabel, ROLE_REGISTRY } from "../../config/roles";

// UAT 24 Okt (audit UI tahap 2) — G5-43: nama peran penyetuju berlabel Indonesia ("Manager" → "Manajer").
const approverLabel = (a) => {
  const key = String(a || "").trim().toLowerCase();
  return ROLE_REGISTRY[key] ? roleLabel(key) : String(a || "").replace(/\bManager\b/g, "Manajer");
};

const BANTUAN = "Tiap orang R&D ditempatkan di satu divisi. Penempatan menentukan baris KPI dan jenjang persetujuan R&D "
  + "orang itu; menu dan hak aksesnya di aplikasi tidak berubah.";

/** Penyetuju tiap tahap R&D, hanya untuk yang tidak bisa membuka Aturan Persetujuan. */
function PenyetujuPerTahap({ info }) {
  const cfg = info?.config || {};
  const stages = info?.stages || [];
  return (
    <section className="cfg-section" data-testid="rnd-matrix">
      <h4 className="cfg-section-title">Siapa menyetujui tiap tahap</h4>
      <p className="cfg-pita" data-testid="rnd-matrix-enforcement">
        <span>Penegakan: <b>{cfg.mode_label || "—"}</b> · Cakupan: <b>{cfg.scope_label || "—"}</b> · Pengaju tidak boleh
          menyetujui sendiri: <b>{cfg.sod ? "aktif" : "nonaktif"}</b></span>
      </p>
      <ResponsiveTable testId="rnd-approver-matrix" rows={stages} rowKey="stage" rowTestId={(r) => `rnd-approver-${r.stage}`}
        empty="Belum ada tahap persetujuan."
        columns={[
          { key: "label", header: "Tahap", mobile: "title", render: (r) => <b>{r.label}</b> },
          { key: "approvers", header: "Penyetuju", mobile: "subtitle", wrap: true,
            render: (r) => (r.approvers || []).map(approverLabel).join(", ") },
          { key: "levels", header: "Jenjang", wrap: true,
            render: (r) => (r.levels || []).map((l) => `${l.level}. ${l.label}: ${String(l.roles_label || "")
              .replace(/\bManager\b/g, "Manajer")}`).join(" · ") },
          { key: "note", header: "Keterangan", wrap: true },
        ]} />
    </section>
  );
}

export default function DivisionsView({ currentUser, selectedEntity }) {
  const { canOpen } = useAppNav();
  const bolehAturan = !!canOpen && canOpen("approval-rules");
  const [data, setData] = useState(null);      // {divisions, approver_matrix, assigned}
  const [matrixInfo, setMatrixInfo] = useState(null);
  const [members, setMembers] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [ok, setOk] = useState("");
  const [divisi, setDivisi] = useState("");
  const [buka, setBuka] = useState(null);      // anggota yang rinciannya terbuka
  const [pilih, setPilih] = useState("");
  const [busy, setBusy] = useState(false);
  const [galatForm, setGalatForm] = useState("");

  const canManage = can(currentUser?.permissions, "rnd", "manage_org");   // PR-T7 — = PUT /rnd/divisions/members

  const params = useMemo(() => (selectedEntity && selectedEntity !== "all" ? { entity_id: selectedEntity } : {}),
    [selectedEntity]);

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const [d, m, mx] = await Promise.all([
        listDivisions(params),
        listDivisionMembers(params),
        bolehAturan ? Promise.resolve(null) : approvalMatrix(params).catch(() => null),
      ]);
      setData(d || null);
      setMembers(m || []);
      setMatrixInfo(mx || null);
      setError(null);
    } catch (e) {
      setError(e);
    } finally {
      setLoading(false);
    }
  }, [params, bolehAturan]);

  useEffect(() => { load(); }, [load]);

  const divisions = data?.divisions || [];
  const namaDivisi = (id) => divisions.find((x) => x.id === id)?.name || "";
  const bukaAnggota = (m) => { setGalatForm(""); setOk(""); setPilih(m.division || ""); setBuka(m); };

  async function simpan() {
    const target = pilih ? namaDivisi(pilih) || pilih : "tanpa divisi";
    setBusy(true);
    setGalatForm("");
    try {
      await setMemberDivision({ name: buka.name, division: pilih }, params);
      setBuka(null);
      setOk(`${buka.name} ditempatkan di ${target}.`);
      await load();
    } catch (e) {
      setGalatForm(errMsg(e, `Gagal menempatkan ${buka.name}.`));
    } finally {
      setBusy(false);
    }
  }

  // G5-43: divisi tersimpan yang tidak ada di daftar divisi R&D (mis. Merchandiser) tetap terlihat sebagai pilihan.
  const opsiDivisi = [{ value: "", label: "Belum ditempatkan" }, ...divisions.map((d) => ({ value: d.id, label: d.name })),
    ...(buka?.division && !divisions.some((d) => d.id === buka.division)
      ? [{ value: buka.division, label: `${buka.division_name || buka.division} (di luar divisi R&D)` }] : [])];
  const cocokDivisi = divisi === "_belum" ? members.filter((m) => !m.division)
    : divisi ? members.filter((m) => m.division === divisi) : members;
  const daftar = useListSearch(cocokDivisi, (m) => `${m.name} ${roleLabel(m.role || "")} ${m.division_name || ""}`,
    { testId: "rnd-members", pageSize: 20 });
  const tersaring = !!divisi || !!daftar.q.trim();
  const ulang = () => { setDivisi(""); daftar.setQ(""); };
  const uraian = divisions.find((d) => d.id === divisi)?.desc || "";

  return (
    <div className="cfg-hub cfg-group-view" data-testid="rnd-divisions-view">
      <ListToolbar testId="rnd-divisions-bilah" count={data ? `${daftar.shown.length} orang` : ""}
        actions={<IconButton icon={RefreshCw} kecil label="Muat ulang" onClick={load} disabled={loading} testId="rnd-divisions-refresh" />}>
        <SearchInput value={daftar.q} onChange={daftar.setQ} placeholder="Cari orang atau peran" testId="rnd-members-search" />
        <FilterSelect testId="rnd-divisions-filter" ariaLabel="Divisi" value={divisi} onChange={setDivisi}
          options={[{ key: "", label: "Semua divisi" },
            ...divisions.map((d) => ({ key: d.id, label: d.name, count: d.member_count })),
            { key: "_belum", label: "Belum ditempatkan", count: members.filter((m) => !m.division).length }]} />
        <HelpTip text={BANTUAN} testId="rnd-divisions-help" label="Tentang penempatan tim R&D" />
      </ListToolbar>
      <OkNotice message={ok} onDismiss={() => setOk("")} testId="rnd-divisions-msg" />
      {uraian ? <p className="cfg-pita" data-testid="rnd-divisions-uraian">{uraian}</p> : null}

      <ResponsiveTable testId="rnd-divisions-members" rows={daftar.pageRows} rowKey="name" what="anggota tim R&D"
        rowTestId={(m) => `rnd-member-row-${m.name}`} onRowClick={bukaAnggota} activeKey={buka?.name}
        loading={loading && !data} error={error} onRetry={load} filtered={tersaring} onReset={ulang}
        empty={tersaring ? null : "Belum ada anggota tim R&D."} footer={daftar.pager}
        columns={[
          { key: "name", header: "Nama", mobile: "title", render: (m) => <b>{m.name}</b> },
          { key: "role", header: "Peran", mobile: "subtitle", render: (m) => (m.role ? roleLabel(m.role) : "—") },
          { key: "division_name", header: "Divisi", mobile: "badge",
            render: (m) => m.division_name || <span className="text-kn-text-2">Belum ditempatkan</span> },
          { key: "source", header: "Akun", mobile: "hidden", render: (m) => (m.source === "designer" ? "Tanpa akun" : "Punya akun") },
        ]} />

      {bolehAturan ? (
        <LinkCard testId="rnd-matrix-policy-link" what="Siapa menyetujui tiap tahap R&D"
          where="Pengaturan › Persetujuan › Aturan Persetujuan" view="approval-rules" preset={{ bagian: "rnd" }} />
      ) : matrixInfo ? <PenyetujuPerTahap info={matrixInfo} /> : null}

      {buka && canManage ? (
        <FormModal open onClose={() => setBuka(null)} title={buka.name} size="sm" testId="rnd-member-form"
          subtitle={buka.role ? roleLabel(buka.role) : "Tanpa akun"} onSubmit={simpan} submitLabel="Simpan penempatan"
          submitDisabled={pilih === (buka.division || "")} busy={busy} error={galatForm} dirty={pilih !== (buka.division || "")}>
          <div className="form-field">
            <span className="form-label">Divisi</span>
            <KNSelect data-testid={`rnd-member-division-${buka.name}`} value={pilih} onValueChange={setPilih}
              options={opsiDivisi} disabled={busy} className="field" aria-label="Divisi" />
          </div>
          <p className="cfg-akibat">{divisions.find((d) => d.id === pilih)?.desc || BANTUAN}</p>
        </FormModal>
      ) : (
        <DetailPopup open={!!buka} onClose={() => setBuka(null)} title={buka?.name || ""} testId="rnd-member-detail"
          subtitle={buka?.role ? roleLabel(buka.role) : "Tanpa akun"} maxWidth="max-w-md">
          <p>Divisi: <b>{buka?.division_name || "Belum ditempatkan"}</b></p>
          <p className="cfg-akibat">{divisions.find((d) => d.id === buka?.division)?.desc || ""}</p>
        </DetailPopup>
      )}
    </div>
  );
}
