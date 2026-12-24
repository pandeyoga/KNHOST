/**
 * LayananBagian (G7-L6) — bagian baku satu layanan luar di Pengaturan › Sistem › Integrasi & Audit: nama, keadaan,
 * kegunaan, pesan hasil, lalu isiannya. Dipakai tiga kunci layanan dan sambungan WhatsApp supaya bentuknya satu.
 */
import ErrorNotice from "../../components/ErrorNotice";
import LoadingLine from "../../components/LoadingLine";
import OkNotice from "../../components/OkNotice";
import StatusBadge from "../../components/StatusBadge";

export const Isian = ({ label, hint, hintTestId, children }) => (
  <div className="grid gap-1">
    <span className="form-label">{label}</span>
    {children}
    {hint ? <span className="text-fs-13 text-kn-text-2" data-testid={hintTestId}>{hint}</span> : null}
  </div>
);

export default function LayananBagian({ testId, judul, guna, keadaan, tone, keadaanTestId, loading, err, onRetry, onTutupErr, errTestId, msg, onTutupMsg, msgTestId, children }) {
  return (
    <section className="grid max-w-3xl gap-3 border-t border-[var(--kn-divider)] pt-4 first:border-t-0 first:pt-0" data-testid={testId}>
      <div>
        <h3 className="flex flex-wrap items-center gap-2 text-fs-14 font-bold">{judul}
          {!loading && keadaan ? <StatusBadge tone={tone} label={keadaan} testId={keadaanTestId} /> : null}</h3>
        {guna ? <p className="mt-1 text-fs-13 text-kn-text-2">{guna}</p> : null}
      </div>
      <ErrorNotice message={err} onRetry={onRetry} onDismiss={onRetry ? undefined : onTutupErr} testId={errTestId} />
      <OkNotice message={msg} onDismiss={onTutupMsg} testId={msgTestId} />
      {loading ? (err ? null : <LoadingLine />) : children}
    </section>
  );
}
