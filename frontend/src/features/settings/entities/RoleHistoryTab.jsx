/**
 * RoleHistoryTab — PR-T6: tab "Riwayat" di editor peran. Dibaca dari `GET /api/access/roles/{id}/history`
 * (selisih potret sebelum/sesudah di jejak audit): Waktu (WIB) · Oleh · Perubahan · Akun terdampak.
 */
import { useCallback, useEffect, useState } from "react";
import { RotateCcw } from "lucide-react";

import { formatDateTime } from "../../../utils/formatters";
import { SummarySkeleton } from "./RoleSummaryPanel";
import { accessRoleHistory, errText } from "./entityApi";
import ResponsiveTable from "../../../components/ResponsiveTable";
import Button from "../../../components/Button";

const MAX_LIST = 8;

function ChangeCell({ item }) {
  const lines = [
    ...(item.added || []).map((t) => `+ ${t}`),
    ...(item.removed || []).map((t) => `− ${t}`),
    ...(item.other || []),
  ];
  const shown = lines.slice(0, MAX_LIST);
  return (
    <div>
      <p className="font-semibold">{item.action_label}</p>
      {shown.map((t) => <p key={t} className="text-kn-text-2">{t}</p>)}
      {lines.length > MAX_LIST && <p className="text-kn-text-2">dan {lines.length - MAX_LIST} perubahan lain</p>}
    </div>
  );
}

export default function RoleHistoryTab({ roleId }) {
  const [items, setItems] = useState(null);
  const [error, setError] = useState("");
  const load = useCallback(() => {
    setItems(null); setError("");
    Promise.resolve().then(() => accessRoleHistory(roleId))
      .then((rows) => setItems(rows || []))
      .catch((e) => { setItems([]); setError(errText(e, "Riwayat tidak bisa dimuat.")); });
  }, [roleId]);
  useEffect(() => { load(); }, [load]);

  if (items === null) return <SummarySkeleton testId="role-history-loading" />;
  if (error) {
    return (
      <div className="flex flex-wrap items-center gap-2" data-testid="role-history-error">
        <p className="text-fs-12 text-kn-danger-text">{error}</p>
        <Button kecil icon={RotateCcw} onClick={load}>Coba lagi</Button>
      </div>
    );
  }
  if (items.length === 0) {
    return <p className="text-fs-12 text-kn-text-2" data-testid="role-history-empty">Belum ada perubahan tercatat.</p>;
  }
  return (
    <ResponsiveTable testId="role-history" rows={items} rowKey={(it, i) => `${it.at}-${i}`} rowTestId={() => "role-history-row"} what="perubahan" columns={[
      { key: "at", header: "Waktu (WIB)", mobile: "title", render: (it) => formatDateTime(it.at) },
      { key: "actor", header: "Oleh", mobile: "subtitle" },
      { key: "perubahan", header: "Perubahan", wrap: true, mobileWrap: true, render: (it) => <ChangeCell item={it} /> },
      { key: "users", header: "Akun terdampak", align: "right" },
    ]} />
  );
}
