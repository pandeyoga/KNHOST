/** L03 LN-034 — ringkasan siklus uji ulang di rincian sample: supplier, acuan, hasil teknis, keputusan PIC. */
import Button from "../../components/Button";
import StatusBadge from "../../components/StatusBadge";
import { Bagian, DaftarNilai } from "../purchasing/daftarBagian";

export default function RevalidationBox({ sample, canPic, onPic, busy }) {
  const rv = sample.revalidation || {};
  const d = sample.decision || {};
  const pic = sample.pic_decision;
  const failed = d.result === "fail";
  const acuan = rv.reference ? `${rv.reference.number}, ${rv.reference.result === "pass" ? "lulus" : rv.reference.result === "fail" ? "gagal" : "belum ada hasil"}` : "Ini uji pertama";
  return (
    <Bagian judul="Uji ulang" testId="reval-box" kanan={sample.status === "pending_pic" && (
      <span className="flex items-center gap-2">
        <span data-testid="reval-box-pending-pic"><StatusBadge tone="danger" label="Menunggu keputusan PIC" /></span>
        {canPic && <Button jenis="utama" kecil disabled={busy} testId="reval-pic-decide-button" onClick={onPic}>Putuskan</Button>}
      </span>)}>
      <DaftarNilai isi={[
        ["Barang", sample.product_sku],
        ["Pemasok", `${rv.supplier_name || "—"}, uji ke-${rv.cycle_no || 1}`, "reval-box-supplier"],
        ["Uji sebelumnya", acuan, "reval-box-reference"],
        d.result && ["Hasil", <span className={failed ? "text-kn-danger-text" : "text-kn-success-text"}>{d.result_label}</span>, "reval-box-result"],
        d.contract_number && ["Kontrak", `${d.contract_number}, tidak diubah`, "reval-box-contract"],
      ]} />
      <p className="mt-2 text-fs-14 text-kn-text-2">Alasan diuji: {rv.reason || "tidak ditulis"}{d.note ? `. Catatan hasil: ${d.note}` : ""}</p>
      {pic && (
        <p className="mt-1 text-fs-14" data-testid="reval-box-pic">
          Keputusan PIC: {pic.action_label} oleh {pic.by}{pic.reason ? `, ${pic.reason}` : ""}{pic.scope?.documents?.length ? `. Dokumen: ${pic.scope.documents.join(", ")}` : ""}{pic.retest_number ? `. Uji berikutnya ${pic.retest_number}` : ""}. Hasilnya tetap gagal.
        </p>
      )}
    </Bagian>
  );
}
