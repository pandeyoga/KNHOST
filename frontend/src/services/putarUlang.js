/**
 * putarUlang — jawaban server yang diputar ulang, untuk SEMUA layar yang mengirim ber-`Idempotency-Key` (G1-F, tinjauan P1).
 *
 * Kejadiannya: simpan → jaringan putus, padahal server sudah mencatat → form ditutup → dibuka lagi dengan isian yang sama.
 * Kunci yang ditahan membuat server menjawab dengan jawaban lama. Kalau layar menulis "dicatat", uang kedua yang sungguh
 * diterima hilang tanpa jejak. Jadi untuk form yang DIBUKA BARU (`dariFormBaru`, `utils/intentKeys.js`):
 *  · membuat dokumen / membayar → tanya: buka yang sudah ada, atau ini pembayaran lain (kunci baru, dikirim lagi);
 *  · mengubah data (PUT/PATCH)  → simpan sungguhan dengan kunci baru; jawaban lama tidak menyimpan apa pun;
 *  · langkah sekali-jadi pada dokumen yang sudah ada (setujui, batalkan, …) → diterima, tetapi diberi tahu.
 * Tekan ulang di form yang sama tidak bertanya. Dokumen lamanya sudah batal → server sendiri menjalankannya sebagai
 * kiriman baru (`backend/idempotency.py`). Dipasang sebagai interseptor di `services/apiClient.js`.
 */
import { toast } from "../hooks/use-toast";
import { formatDate, formatTime, todayWib, wibDate } from "../utils/formatters";
import { dariFormBaru, gantiKunci, headerOf } from "../utils/intentKeys";
import { askChoice } from "./confirmService";

export const EVENT_BUKA_DOKUMEN = "kn-buka-dokumen";
const KUNCI = "Idempotency-Key";
const PEMBAYARAN = /\/(ar-receipts|pay|bayar|pay-reimburse|pay-from-bank-line\/[^/]+|repay|settle|settlements|refunds|redeem|receipt|payment-reports|cash-deposits|return-remainder|remittances|simulate-payment)\/?$/;
const SEKALI_JADI = new RegExp("/(approve|reject|submit|submit-for-approval|verify|confirm|cancel|cancel-draft|batal|batal-ajuan|void|"
  + "void-receipt|anulir|ajukan|setujui|tolak|putuskan|decide|decision|post|post-gl|repost|issue|close|close-remaining|close-contract|"
  + "reopen|resume|retry|start|complete|finish-count|ship|receive|reverse|reverse-writeoff|waive|reset|pause|end|schedule|dispute|"
  + "match|match-split|unmatch|ignore|unignore|reconcile|refresh|recalculate|dispatch|invoice|discard|withdraw|revoke|read|remind)/?$");

const jalurOf = (url) => String(url || "").split(/[?#]/)[0];
export function keteranganDari(res) {
  try { return JSON.parse(decodeURIComponent(headerOf(res?.headers, "x-idempotent-doc") || "")) || {}; } catch (_) { return {}; }
}
/** "pukul 10.32 WIB", dengan tanggal bila bukan hari ini. */
const pukul = (at) => (!at ? "tadi" : `pukul ${formatTime(at)}${wibDate(at) === todayWib() || !wibDate(at) ? "" : `, ${formatDate(at)}`}`);
/** "Pembayaran ini sudah tercatat sebagai KSC/KW-1 pukul 10.32 WIB" (`pada` = nomor dokumen induknya). */
export function kalimatTercatat(url, ket) {
  const nomor = ket.number ? ` ${ket.pada ? "pada" : "sebagai"} ${ket.number}` : "";
  return `${PEMBAYARAN.test(jalurOf(url)) ? "Pembayaran" : "Data"} ini sudah tercatat${nomor} ${pukul(ket.at)}`;
}

function kirimBaru(cfg, kirim) {
  const lama = headerOf(cfg.headers, KUNCI); const baru = gantiKunci(lama);
  const asli = typeof cfg.headers?.toJSON === "function" ? cfg.headers.toJSON() : { ...cfg.headers };
  const headers = Object.fromEntries(Object.entries(asli).filter(([n]) => n.toLowerCase() !== KUNCI.toLowerCase()));
  // Sebagian pintu juga membawa kuncinya di dalam isi (karung BS): ikut diganti.
  const data = typeof cfg.data === "string" ? cfg.data.split(lama).join(baru) : cfg.data;
  return kirim({ ...cfg, data, headers: { ...headers, [KUNCI]: baru } });
}

/** Belum ada yang tercatat lagi: form menerima galat berkalimat; kuncinya ditahan supaya percobaan berikutnya bertanya lagi. */
const tidakDikirim = (cfg, teks) => Object.assign(new Error(teks), {
  config: cfg, code: "SUDAH_TERCATAT", isAxiosError: true,
  response: { status: 409, statusText: "", config: cfg, headers: { "x-idempotency-retry": "true" }, data: { detail: { code: "SUDAH_TERCATAT", message: teks } } } });

export async function periksaPutarUlang(res, kirim) {
  const cfg = res?.config;
  if (!cfg || headerOf(res.headers, "x-idempotent-replay") !== "true") return res;
  if (headerOf(cfg.headers, "X-Idempotency-Auto") || !dariFormBaru(headerOf(cfg.headers, KUNCI))) return res;   // antrean HP mengurus sendiri
  const metode = String(cfg.method || "post").toLowerCase(); const url = jalurOf(cfg.url);
  if (metode === "put" || metode === "patch") return kirimBaru(cfg, kirim);
  const ket = keteranganDari(res);
  if (metode === "delete" || SEKALI_JADI.test(url)) {
    setTimeout(() => toast({ title: "Kiriman sebelumnya sudah sampai",
      description: `Langkah ini sudah tersimpan ${pukul(ket.at)}. Bila keadaannya belum berubah, tekan sekali lagi.` }), 0);
    return res;
  }
  const kalimat = kalimatTercatat(url, ket); const kata = PEMBAYARAN.test(url) ? "pembayaran" : "data";
  const pilih = await askChoice({
    testId: "putar-ulang", title: "Sudah tercatat", cancelLabel: "Kembali ke formulir",
    message: `${kalimat}. Kiriman sebelumnya ternyata sampai walau jaringannya terputus.`,
    choices: [
      ket.link?.view ? { key: "buka", label: "Buka yang sudah ada", description: "Tidak dicatat lagi." }
        : { key: "buka", label: "Pakai yang sudah ada", description: "Tidak dicatat lagi, formulir ditutup." },
      { key: "lain", label: `Ini ${kata} lain`, description: `Dicatat sebagai ${kata} baru dengan isian yang sama.` },
    ],
  });
  if (pilih === "lain") return kirimBaru(cfg, kirim);
  if (pilih === "buka") {
    setTimeout(() => {   // sesudah form menerima galatnya
      window.dispatchEvent(new CustomEvent(EVENT_BUKA_DOKUMEN, { detail: { link: ket.link?.view ? ket.link : null } }));
      toast({ title: "Tidak dicatat dua kali", description: `${ket.number || "Data ini"} sudah tercatat ${pukul(ket.at)}.` });
    }, 0);
  }
  throw tidakDikirim(cfg, `${kalimat}, jadi belum dikirim lagi.`);
}
