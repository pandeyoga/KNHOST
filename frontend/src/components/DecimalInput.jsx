/**
 * DecimalInput (Fase A · PS-15/R5) — satu-satunya isian angka berkoma: jumlah, panjang, berat, persen, faktor.
 * Uang memakai `MoneyInput`. `type="number"` hanya untuk bilangan bulat (dijaga `scripts/guardrails/verify_isian_angka.py`).
 *
 * `<input type="number">` membaca angka menurut bahasa peramban: di peramban berbahasa Inggris koma yang diketik dibuang,
 * jadi "120,5" menjadi 1205 tanpa peringatan. Kotak ini isian teks berpapan angka, hasilnya sama di semua peramban.
 *
 * P1-D (Des 2026) — sama seperti `MoneyInput`: yang DIKETIK tetap tampil apa adanya, tetapi `onChange` menerima teks
 * bertitik desimal ("120.5"; "" bila kosong atau belum angka). Pemanggil yang memakai `Number(v)`, `parseDecimal(v)`, atau
 * mengirimnya langsung ke server mendapat angka yang sama. Nilai dari pemanggil ditulis dengan koma (233.37 → "233,37").
 * "1.250" dibaca 1,25 (satu titik = desimal, sama dengan server), jadi kotak menyebut bacaannya.
 *
 * Props: value, onChange(teks), placeholder, className, disabled, data-testid, suffix (satuan),
 *        min/max (bingkai merah bila di luar batas), invalid (paksa bingkai merah),
 *        rapikan(teks) → angka: batas yang langsung berlaku bagi pemanggil (mis. paling sedikit 1). Kotak tetap menampilkan
 *        yang diketik dan baru menulis angka yang sudah dibatasi saat ditinggalkan; `onChange` menerima angka itu.
 */
import { useState } from "react";
import { isDecimalDraft, parseDecimal } from "../utils/decimalInput";
import { formatDecimal, isMasked, NOMINAL_MASK } from "../utils/formatters";
import { PESAN_TERTUTUP } from "../utils/isianTertutup";

const berkoma = (v) => (/^-?\d+\.\d+$/.test(v) ? v.replace(".", ",") : v);
const bertitik = (teks) => { const n = parseDecimal(teks); return teks === "" || Number.isNaN(n) ? "" : String(n); };
/** Kosong dan nol dianggap nilai yang sama saat mengetik: pemanggil yang menyimpan "" sebagai 0 (atau 0 sebagai "") tidak
 *  menghapus "0," yang sedang diketik dan tidak menyisipkan 0 ke kotak yang baru dikosongkan. */
const nol = (v) => v === "" || Number(v) === 0;
const MIRIP_RIBUAN = /^-?[1-9]\d{0,2}\.\d{3}$/;

export default function DecimalInput({
  value, onChange, placeholder = "", className = "field", disabled = false,
  suffix = "", min = null, max = null, invalid = false, rapikan = null, onBlur, ...rest
}) {
  const pegang = value === null || value === undefined ? "" : String(value);
  // `src` = nilai yang terakhir dikirim untuk `draf`. Selama pemanggil memegang angka itu, teks ketikan yang tampil.
  const [st, setSt] = useState({ draf: null, src: null });
  if (isMasked(value)) {   // G2-D — tidak tampil untuk akun ini: hanya dibaca, nilainya tidak berubah saat disimpan
    return <input {...rest} type="text" readOnly value={NOMINAL_MASK} title={PESAN_TERTUTUP} className={`${className} text-kn-text-2`} />;
  }
  const mengetik = st.src !== null && (st.src === pegang || (nol(st.src) && nol(pegang)));
  const text = mengetik ? st.draf : berkoma(pegang);
  const n = text === "" ? NaN : parseDecimal(text);
  const bukanAngka = Number.isNaN(n) && !/^-?[.,]?$/.test(text);
  const bad = invalid || bukanAngka || (!Number.isNaN(n) && ((min !== null && n < Number(min)) || (max !== null && n > Number(max))));
  const id = rest["data-testid"];

  const kotak = (
    <input
      {...rest}
      type="text"
      inputMode="decimal"
      autoComplete="off"
      disabled={disabled}
      placeholder={placeholder}
      value={text}
      aria-invalid={bad || undefined}
      onBlur={(e) => { if (rapikan) setSt({ draf: null, src: null }); onBlur?.(e); }}
      onChange={(e) => {
        const next = e.target.value.replace(/^(-?)0+(?=\d)/, "$1");   // "05" → "5"
        // Teks yang belum selesai ("10,") boleh; huruf dan simbol lain diabaikan supaya tidak ikut terkirim.
        if (!isDecimalDraft(next)) return;
        const kirim = rapikan ? rapikan(bertitik(next)) : bertitik(next);
        setSt({ draf: next, src: String(kirim) });
        onChange?.(kirim);
      }}
      className={`${className} tabular-nums ${bad ? "!border-kn-danger-text" : ""} ${suffix ? "pr-12" : ""}`}
    />
  );
  return (
    <>
      {suffix ? (
        <div className="relative">
          {kotak}
          <span className="pointer-events-none absolute right-2 top-1/2 -translate-y-1/2 text-fs-12 font-semibold text-kn-text-2">
            {suffix}
          </span>
        </div>
      ) : kotak}
      {mengetik && MIRIP_RIBUAN.test(text) && (
        <span role="status" data-testid={id ? `${id}-terbaca` : undefined} className="block text-fs-12 text-kn-warning-text">
          Terbaca {formatDecimal(n, 3)}. Seribu ke atas ditulis tanpa titik.
        </span>
      )}
    </>
  );
}
