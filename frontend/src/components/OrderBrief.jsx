/**
 * OrderBrief — isi pesanan khusus yang ikut ke dokumen penerimanya (G1-A). Satu tampilan untuk komputer dan HP:
 *  · OrderBriefPanel  — isi lengkap (catatan berjudul, spesifikasi, jumlah, tenggat, warna, foto) di PR, PO, dan order makloon;
 *  · OrderBriefPhotos — fotonya saja (sample: catatannya sudah ada di brief);
 *  · WantedColors     — warna yang diminta, dari Pustaka maupun warna bebas (nama / hex / Pantone + catatan).
 * Data: `order_briefs[]` (backend `special_order_brief.susun_brief`). Dokumen tanpa isi pesanan khusus → tidak tampil apa pun.
 */
import AttachmentGallery from "./AttachmentThumb";
import TitikWarna from "./TitikWarna";
import { formatDate, formatQty } from "../utils/formatters";

/** Nama satu warna: "KN-01 · Biru", "Merah Bata", "Pantone 18-1444 TCX", atau hexnya. */
export function colorText(c) {
  const nama = [c?.code, c?.name].filter(Boolean).join(" · ");
  return nama || (c?.pantone_code ? `Pantone ${c.pantone_code}` : c?.hex) || "—";
}

/** Warna sample: `color_target` (bisa sudah dilengkapi MD) di depan, warna lain dari pesanannya menyusul. */
export function sampleColors(sample) {
  const pesanan = (sample?.order_briefs || []).flatMap((b) => b.colors || []);
  const t = sample?.color_target || {};
  return t.name || t.hex || t.pantone_code ? [t, ...pesanan.slice(1)] : pesanan;
}

export function WantedColors({ colors, testId = "wanted-colors", className = "" }) {
  const list = (colors || []).filter(Boolean);
  if (!list.length) return null;
  return (
    <div className={`flex flex-wrap gap-1.5 ${className}`} data-testid={testId}>
      {list.map((c, i) => {
        const nama = colorText(c);
        const rinci = [c.pantone_code && !nama.includes(c.pantone_code) ? `Pantone ${c.pantone_code}` : "", c.hex && !nama.includes(c.hex) ? c.hex : "",
          c.note, !c.color_id && !c.code ? "belum ada di Pustaka" : ""].filter(Boolean).join(" · ");
        return (
          <span key={`${c.color_id || nama}-${i}`} data-testid={`${testId}-${i}`}
            className="inline-flex max-w-full items-center gap-1.5 rounded-lg border border-kn-divider px-2 py-0.5 text-fs-12 text-kn-text">
            <TitikWarna hex={c.hex || ""} nama={c.name || c.code || c.pantone_code} ukuran={12} />
            <span className="min-w-0 break-words">{nama}{rinci && <span className="text-kn-text-2"> · {rinci}</span>}</span>
          </span>
        );
      })}
    </div>
  );
}

export function OrderBriefPhotos({ briefs, fileUrl, testId = "order-photos", size = 68 }) {
  const foto = (briefs || []).flatMap((b) => b.references || []);
  if (!foto.length) return null;
  return (
    <div>
      <p className="mb-1 text-fs-12 font-semibold text-kn-text-2">Foto dari pesanan · {foto.length}</p>
      <AttachmentGallery size={size} testId={testId}
        items={foto.map((f) => ({ url: fileUrl(f.id), filename: f.filename, content_type: f.content_type, caption: f.caption }))} />
    </div>
  );
}

function Baris({ label, children }) {
  return (
    <div className="min-w-0">
      <dt className="text-fs-12 text-kn-text-2">{label}</dt>
      <dd className="whitespace-pre-wrap break-words text-fs-13 text-kn-text">{children}</dd>
    </div>
  );
}

export default function OrderBriefPanel({ briefs, fileUrl, testId = "order-brief", className = "section-card !p-3" }) {
  const list = briefs || [];
  if (!list.length) return null;
  return (
    <section className={className} data-testid={testId}>
      <p className="text-fs-13 font-semibold text-kn-text">Isi pesanan khusus</p>
      <div className="divide-y divide-kn-divider">
        {list.map((b, i) => (
          <div key={`${b.special_order_id}-${b.special_order_item_id || i}`} className="grid gap-2 py-2 first:pt-1 last:pb-0" data-testid={`${testId}-item-${i}`}>
            <p className="break-words text-fs-12 text-kn-text-2">
              <b className="text-kn-text">{b.special_order_number}</b>{b.customer_name ? ` · ${b.customer_name}` : ""}{b.line_no ? ` · item ${b.line_no}` : ""}{b.title ? ` · ${b.title}` : ""}
            </p>
            <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 sm:grid-cols-3">
              {Number(b.quantity) > 0 && <Baris label="Jumlah">{formatQty(b.quantity)} {b.unit}</Baris>}
              {b.target_date && <Baris label="Tenggat ke pelanggan">{formatDate(b.target_date)}</Baris>}
              {(b.specs || []).map((s) => <Baris key={s.label} label={s.label}>{s.value}</Baris>)}
            </dl>
            <WantedColors colors={b.colors} testId={`${testId}-colors-${i}`} />
            {(b.notes || []).length > 0 && (
              <dl className="grid gap-1.5">{b.notes.map((n) => <Baris key={n.key} label={n.label}>{n.text}</Baris>)}</dl>
            )}
            <OrderBriefPhotos briefs={[b]} fileUrl={fileUrl} testId={`${testId}-photos-${i}`} />
          </div>
        ))}
      </div>
    </section>
  );
}
