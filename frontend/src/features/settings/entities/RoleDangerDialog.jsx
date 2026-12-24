/** RoleDangerDialog — konfirmasi in-app untuk hapus peran / kembalikan ke bawaan / pindah akun massal. */
import { Trash2, RotateCcw, ArrowRightLeft, AlertTriangle, GitMerge } from "lucide-react";

import Button from "../../../components/Button";
import FormModal from "../../../components/FormModal";

const META = {
  delete: {
    icon: Trash2, jenis: "bahaya", confirm: "Ya, hapus peran",
    title: (l) => `Hapus peran “${l}”?`,
    body: () => "Peran beserta pengaturan hak aksesnya dihapus permanen. Tindakan ini tidak bisa dibatalkan.",
  },
  reset: {
    icon: RotateCcw, confirm: "Ya, kembalikan",
    title: (l) => `Kembalikan “${l}” ke bawaan?`,
    body: () => "Izin, menu yang disembunyikan, dan akses lintas PT peran ini dikembalikan ke bawaan sistem. Akun yang memakainya langsung mengikuti.",
  },
  // PR-T9 — peran kustom mengikuti izin baru peran dasarnya yang tertunda.
  follow: {
    icon: GitMerge, confirm: "Ya, ikuti",
    title: () => "Ikuti izin baru peran dasar?",
    body: (x) => x?.list || "—",
  },
  move: {
    icon: ArrowRightLeft, confirm: "Ya, pindahkan",
    title: (l, x) => `Pindahkan ${x?.count ?? ""} akun dari “${l}”?`,
    body: (x) => `Semua akun berperan ini akan berpindah ke peran “${x?.targetLabel || "—"}” dan langsung mengikuti hak aksesnya (paling lama 1 menit). Peran asal menjadi kosong dan bisa dihapus.`,
  },
};

export default function RoleDangerDialog({ kind, roleLabel, extra, busy, onCancel, onConfirm }) {
  const m = META[kind] || META.delete;
  return (
    <FormModal open onClose={onCancel} busy={busy} size="sm" dirty={false} testId="role-editor-danger" icon={AlertTriangle} title={m.title(roleLabel, extra)}
      footer={(
        <div className="kn-modal-actions">
          <Button testId="role-editor-danger-cancel" disabled={busy} onClick={onCancel}>Batal</Button>
          <Button jenis={m.jenis || "utama"} icon={m.icon} sibuk={busy} testId="role-editor-danger-confirm" onClick={onConfirm}>{m.confirm}</Button>
        </div>
      )}>
      <p className="text-fs-14">{m.body(extra)}</p>
    </FormModal>
  );
}
