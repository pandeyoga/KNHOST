// G2-E (MK-3) — kotak "Rantai artikel" di ringkasan Wizard Order Makloon: hasil POST /makloon-orders/chain-check
// (kain dasar + kain dasar pengganti, rute terdaftar, data belum lengkap). Aturan simpan tetap di server
// (`makloon_order_service._periksa_rantai`); kotak ini hanya menyebut lebih dulu apa yang akan diminta.
import { TriangleAlert } from "lucide-react";

const DATA_KINDS = ["tanpa_tahap", "tanpa_induk", "tanpa_kain_dasar", "tanpa_rute"];

/** G2-E (MK-3) — hasil pratinjau rantai artikel di ringkasan Wizard. Mode PT "off": hanya data belum lengkap sebagai
 *  catatan; "warn": semua temuan sebagai peringatan; "block": temuan wajib alasan (+ izin menyimpang dari rute). */
export default function MakloonChainCheck({ chain, reason, onReason }) {
  if (!chain) return <p className="text-fs-12 text-kn-text-2" data-testid="wizard-chain-loading">Memeriksa rantai artikel…</p>;
  if (chain.error) return <p className="text-fs-12 text-kn-text-2" data-testid="wizard-chain-error">{chain.error}</p>;
  const shown = (chain.findings || []).filter((f) => chain.mode !== "off" || DATA_KINDS.includes(f.kind));
  const info = chain.info || [];
  if (!shown.length && !info.length) {
    return chain.route ? (
      <p className="text-fs-12 text-kn-success-text" data-testid="wizard-chain-ok">
        Rantai artikel sesuai rute “{chain.route.name}”{chain.artikel ? ` (${chain.artikel})` : ""}.
      </p>
    ) : null;
  }
  const block = chain.mode === "block" && (chain.findings || []).length > 0;
  const title = chain.mode === "off" ? "Data rantai artikel belum lengkap (belum diperiksa di PT ini)"
    : block ? "SPK ini menyimpang dari rantai artikel — wajib alasan" : "Rantai artikel: akan dicatat sebagai peringatan";
  return (
    <div data-testid="wizard-chain-check" className={`rounded-lg border px-3 py-2 ${block ? "border-kn-danger bg-kn-danger-soft" : "border-kn-divider bg-kn-warning-soft"}`}>
      <p className={`flex items-center gap-1.5 text-fs-12 font-bold ${block ? "text-kn-danger-text" : "text-kn-warning-text"}`}>
        <TriangleAlert size={12} /> {title}
      </p>
      <ul className="mt-1 space-y-1 text-fs-12 text-kn-warning-text">
        {shown.map((f, i) => <li key={`f${i}`} data-testid={`wizard-chain-finding-${i}`}>• {f.message}</li>)}
        {info.map((f, i) => <li key={`i${i}`} className="text-kn-text-2" data-testid={`wizard-chain-info-${i}`}>• {f.message}</li>)}
      </ul>
      {block && (
        <div className="mt-2 space-y-1">
          <label className="block">
            <span className="mb-1 block text-fs-12 font-semibold text-kn-text-2">Alasan menyimpang dari rute *</span>
            <input data-testid="wizard-chain-reason" className="field" value={reason || ""}
              onChange={(e) => onReason(e.target.value)} placeholder="mis. greige lurik habis, pakai greige pengganti" />
          </label>
          {chain.needs_permission && (
            <p className="text-fs-12 font-semibold text-kn-danger-text" data-testid="wizard-chain-no-permission">
              Anda belum punya izin “Menyimpang dari rute artikel”. Ikuti rute dan kain dasar artikel, atau minta pemegang
              izin itu membuat SPK ini.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
