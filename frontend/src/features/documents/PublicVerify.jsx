// PublicVerify — halaman verifikasi dokumen PUBLIK (tanpa login).
// Route: /verify-document/:code (di-handle App.js sebelum gate login).
import { useEffect, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { ShieldCheck, ShieldX, Loader2, FileText, Building2, CalendarClock, Fingerprint } from "lucide-react";
import { formatDate } from "../../utils/formatters";

export default function PublicVerify({ code }) {
  const [state, setState] = useState({ loading: true, data: null, error: "" });

  useEffect(() => {
    (async () => {
      try {
        const r = await axios.get(`${API}/esign/verify/${encodeURIComponent(code)}`);
        setState({ loading: false, data: r.data, error: "" });
      } catch (e) {
        setState({ loading: false, data: null, error: "Tidak dapat memuat status verifikasi." });
      }
    })();
  }, [code]);

  const { loading, data, error } = state;
  const valid = data?.valid;

  return (
    <div className="min-h-screen w-full bg-gradient-to-b from-kn-action-soft to-kn-neutral-soft px-4 py-10">
      <div className="mx-auto w-full max-w-[560px]">
        <div className="mb-5 flex items-center justify-center gap-2 text-kn-action">
          <FileText size={20} />
          <span className="text-fs-16 font-extrabold tracking-tight">Kain Nusantara · Verifikasi Dokumen</span>
        </div>

        <div className="overflow-hidden rounded-2xl bg-white shadow-xl">
          {loading ? (
            <div className="flex flex-col items-center gap-2 py-16 text-kn-text-2">
              <Loader2 size={26} className="animate-spin text-kn-action" /><span className="text-fs-13">Memuat…</span>
            </div>
          ) : valid ? (
            <>
              {data.version_status === "current" ? (
                <div className="flex flex-col items-center gap-2 bg-kn-success-soft px-6 py-7 text-center" data-testid="pv-status-current">
                  <ShieldCheck size={48} className="text-kn-success-text" />
                  <h1 className="text-fs-20 font-extrabold text-kn-success-text">Dokumen Terverifikasi</h1>
                  <p className="text-fs-13 text-kn-success-text">Tanda tangan sah untuk isi dokumen versi saat ini.</p>
                </div>
              ) : (
                <div className="flex flex-col items-center gap-2 bg-kn-warning-soft px-6 py-7 text-center" data-testid={`pv-status-${data.version_status || "legacy_unbound"}`}>
                  <ShieldCheck size={48} className="text-kn-warning-text" />
                  <h1 className="text-fs-20 font-extrabold text-kn-warning-text">
                    {data.version_status === "superseded" ? "Dokumen Telah Berubah" : "Versi Tidak Dapat Dipastikan"}
                  </h1>
                  <p className="text-fs-13 text-kn-warning-text">
                    {data.version_status === "superseded"
                      ? "Tanda tangan ini hanya berlaku untuk versi yang ditandatangani (hash di bawah). Isi dokumen sekarang berbeda dan belum ditandatangani ulang."
                      : "Tanda tangan dibuat sebelum pengikatan versi; kecocokan isi dokumen tidak dapat dipastikan."}
                  </p>
                </div>
              )}
              <div className="grid gap-3 px-6 py-5">
                <Field icon={FileText} label="Dokumen" value={`${data.doc_label}${data.number ? " · " + data.number : ""}`} testId="pv-doc" />
                <Field icon={Building2} label="Entitas" value={data.entity_name || "-"} />
                <Field icon={CalendarClock} label="Ditandatangani" value={String(data.signed_at || "").slice(0, 19).replace("T", " ")} />
                <div className="grid gap-1">
                  <span className="text-fs-12 font-semibold text-kn-text-2">Penandatangan</span>
                  <div className="grid gap-1">
                    {(data.signers || []).map((s, i) => (
                      <div key={i} className="flex items-center justify-between rounded-lg border border-kn-divider px-3 py-1.5" data-testid={`pv-signer-${i}`}>
                        <span className="text-fs-13 font-semibold">{s.name}{s.role ? ` · ${s.role}` : ""}</span>
                        <span className="text-fs-12 text-kn-text-2">{formatDate(s.signed_at)}</span>
                      </div>
                    ))}
                  </div>
                </div>
                <div className="flex items-start gap-2 rounded-lg bg-kn-neutral-soft px-3 py-2">
                  <Fingerprint size={14} className="mt-0.5 shrink-0 text-kn-text-2" />
                  <div className="min-w-0">
                    <span className="text-fs-12 font-semibold text-kn-text-2">Hash Versi Ditandatangani (SHA-256)</span>
                    <p className="break-all font-mono text-fs-12 text-kn-text-2" data-testid="pv-doc-hash">{data.doc_hash}</p>
                  </div>
                </div>
                <div className="text-center text-fs-12 text-kn-text-2">Kode verifikasi: <b className="font-mono text-kn-action">{data.code}</b></div>
              </div>
            </>
          ) : (
            <div className="flex flex-col items-center gap-2 px-6 py-14 text-center">
              <ShieldX size={48} className="text-kn-danger-text" />
              <h1 className="text-fs-20 font-extrabold text-kn-danger-text">Kode Tidak Valid</h1>
              <p className="text-fs-13 text-kn-text-2">{error || `Tidak ada dokumen dengan kode “${code}”.`}</p>
            </div>
          )}
        </div>
        <p className="mt-4 text-center text-fs-12 text-kn-text-2">Halaman ini dapat diakses publik untuk memverifikasi keaslian dokumen.</p>
      </div>
    </div>
  );
}

function Field({ icon: Icon, label, value, testId }) {
  return (
    <div className="flex items-center gap-2" data-testid={testId}>
      <Icon size={14} className="shrink-0 text-kn-text-2" />
      <span className="text-fs-12 font-semibold text-kn-text-2 w-[110px] shrink-0">{label}</span>
      <span className="text-fs-13 font-semibold text-kn-text">{value}</span>
    </div>
  );
}
