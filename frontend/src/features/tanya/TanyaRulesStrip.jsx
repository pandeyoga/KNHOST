import { Settings2 } from "lucide-react";
import Button from "../../components/Button";
import StatusBadge from "../../components/StatusBadge";
import { openConfig } from "../settings/config/configDeepLink";
import { ATTRIBUTION_LABELS, SALES_DEF_LABELS } from "./tanyaFormat";

/** Keterangan aturan yang dipakai jawaban, satu baris kecil di bawah bidang tanya: arti "penjualan", pembagian tim, keadaan
 *  layanan jawaban, dan pemakaian bulan ini (hanya pemegang izin mengubah aturannya). */
export function TanyaRulesStrip({ status }) {
  if (!status) return null;
  const [tone, label] = status.chat_enabled ? ["success", status.mock ? "Mode uji (tiruan)" : "Aktif"]
    : ["warning", status.has_key ? "Kunci ada, belum diaktifkan" : "Menunggu kunci penyedia model"];
  return (
    <div className="tanya-rules" data-testid="tanya-rules-strip">
      <span className="tanya-rule">Arti &ldquo;penjualan&rdquo;:
        <span className="tanya-rule-value" data-testid="tanya-rule-sales-definition">{SALES_DEF_LABELS[status.sales_definition] || status.sales_definition}</span>
      </span>
      <span className="tanya-rule">Kredit sales tim:
        <span className="tanya-rule-value" data-testid="tanya-rule-attribution">{ATTRIBUTION_LABELS[status.sales_attribution] || status.sales_attribution}</span>
      </span>
      <span className="tanya-rule">Chat AI: <StatusBadge tone={tone} label={label} testId="tanya-ai-status" /></span>
      {status.can_edit_rules && status.budget && (
        <span className="tanya-rule">Biaya AI bulan ini:
          <span className={`tanya-rule-value ${status.budget.exceeded ? "tanya-over" : ""}`} data-testid="tanya-budget">
            ${Number(status.budget.spent_usd || 0).toFixed(2)} dari ${Number(status.budget.limit_usd || 0).toFixed(0)}{status.budget.exceeded ? " (habis)" : ""}
          </span>
        </span>
      )}
      {status.can_edit_rules && (
        <Button jenis="teks" kecil icon={Settings2} className="tanya-rules-btn" testId="tanya-edit-rules"
          onClick={() => openConfig({ key: "ai.sales_definition", group: "asisten-analitik" })}>Atur di Pusat Pengaturan</Button>
      )}
    </div>
  );
}
