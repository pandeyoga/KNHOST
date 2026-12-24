/**
 * RiwayatDokumen — perjalanan status satu surat di jendela Jejak Dokumen: kapan, dari status apa ke status apa, oleh siapa,
 * dan siapa yang memegangnya sekarang (G2-B). Sumber: `GET /documents/kejadian/{jenis}/{id}`.
 * Surat yang jenisnya tidak punya status tidak menampilkan bagian ini. Terbaru di atas; yang lama dibuka dengan satu tombol.
 * Yang tidak tercatat dikatakan apa adanya: `terputus` = perjalanan ke status sekarang, `lubang` = sebelum satu kejadian.
 */
import { useCallback, useEffect, useState } from "react";
import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import { formatDate } from "../../../utils/formatters";
import { errText, fetchKejadian, when } from "./traceApi";

const AWAL = 6;

const teksKejadian = (k) => {
  if (!["dibuat", "status"].includes(k.event)) return k.event_label;
  if (k.event === "dibuat" || !k.label_ke) return k.label_ke ? `Dibuat · ${k.label_ke}` : k.event_label;
  return k.label_dari ? `${k.label_dari} → ${k.label_ke}` : k.label_ke;
};

const pemegangTeks = (p = {}) => {
  const siapa = p.pic_name || (p.pemilik === "gudang" ? p.warehouse_name : "");
  return [siapa && `Dipegang ${siapa}`, p.due_at && `${siapa ? "target" : "Target"} ${formatDate(p.due_at)}`].filter(Boolean).join(" · ");
};

export default function RiwayatDokumen({ docType, docId }) {
  const [data, setData] = useState(null);
  const [err, setErr] = useState("");
  const [semua, setSemua] = useState(false);

  const muat = useCallback(() => {
    let aktif = true;
    setErr("");
    fetchKejadian(docType, docId)
      .then((d) => { if (aktif) setData(d); })
      .catch((e) => { if (aktif) setErr(errText(e, "Riwayat status belum bisa dimuat.")); });
    return () => { aktif = false; };
  }, [docType, docId]);
  useEffect(() => muat(), [muat]);

  if (err) return <ErrorNotice message={err} onRetry={muat} testId="riwayat-error" />;
  const baris = [...(data?.kejadian || [])].reverse();
  if (!baris.length) return null;
  const pemegang = data.selesai ? "" : pemegangTeks(data.pemegang);
  const tampil = semua ? baris : baris.slice(0, AWAL);
  return (
    <section className="mt-4 border-t border-kn-divider pt-3" data-testid="riwayat-dokumen">
      <div className="flex flex-wrap items-baseline justify-between gap-x-3">
        <h3 className="text-fs-14 font-semibold">Riwayat status</h3>
        {pemegang && <p className="text-fs-12 text-kn-text-2" data-testid="riwayat-pemegang">{pemegang}</p>}
      </div>
      {data.terputus && (
        <p className="mt-1 text-fs-12 text-kn-text-2" data-testid="riwayat-terputus">
          Sekarang {data.status_label}. Perjalanannya sampai ke status itu tidak tercatat.
        </p>
      )}
      <ol className="mt-2 divide-y divide-kn-divider">
        {tampil.map((k, i) => (
          <li key={`${k.at}-${k.status_ke}-${i}`} className="py-2 text-fs-13" data-testid="riwayat-baris">
            <p className="font-medium">{teksKejadian(k)}</p>
            <p className="text-fs-12 text-kn-text-2">{[when(k.at), k.actor_name].filter(Boolean).join(" · ")}</p>
            {k.note && <p className="text-fs-12">{k.note}</p>}
            {k.lubang && <p className="text-fs-12 text-kn-text-2" data-testid="riwayat-lubang">Ada perpindahan sebelum ini yang tidak tercatat.</p>}
          </li>
        ))}
      </ol>
      {baris.length > AWAL && (
        <Button onClick={() => setSemua((v) => !v)} testId="riwayat-semua">
          {semua ? "Ringkas" : `Lihat semua (${baris.length})`}
        </Button>
      )}
    </section>
  );
}
