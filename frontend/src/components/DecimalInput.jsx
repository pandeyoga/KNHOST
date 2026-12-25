/**
 * DecimalInput (Fase A · PS-15/R5) — satu-satunya isian angka berkoma: jumlah, panjang, berat, persen, faktor.
 * Uang memakai `MoneyInput`. `type="number"` hanya untuk bilangan bulat (dijaga `scripts/guardrails/verify_isian_angka.py`).
 *
 * `<input type="number">` membaca angka menurut bahasa peramban: di peramban berbahasa Inggris koma yang diketik dibuang,
 * jadi "120,5" menjadi 1205 tanpa peringatan. Kotak ini isian teks berpapan angka, hasilnya sama di semua peramban.
 *
 * P1-D (Des 2026) — arti ketikan: titik = ribuan, koma = desimal, sama dengan tulisan angka di layar dan dengan server
 * ("1.400,5" = 1400,5; "1.400" = 1400; "60.5" = 60,5; aturan lengkap di `utils/decimalInput.js`). Bila tulisannya bisa salah
 * dibaca, hasil bacanya ditulis di bawah kotak ("= 1.400 kg") dengan tombol untuk arti yang lain, juga untuk papan angka HP
 * yang tidak punya koma.
 *
 * `onChange` menerima teks baku ("1400.5"; "" bila kosong atau belum angka) yang artinya sama bagi `Number(v)`,
 * `parseDecimal(v)`, dan server. Nilai dari pemanggil tampil berkelompok (1400.5 → "1.400,5"); selama diisi titiknya
 * dilepas ("1400,5") supaya menghapus satu angka tidak mengubah ribuan menjadi pecahan.
 * Nilai awal berupa angka dikirim apa adanya; bila harus teks, pakai `teksBaku(n)`, bukan `String(n)`.
 *
 * Props: value, onChange(teks), placeholder, className, disabled, data-testid, suffix (satuan),
 *        min/max (bingkai merah bila di luar batas), invalid (paksa bingkai merah),
 *        rapikan(teks) → angka: batas yang langsung berlaku bagi pemanggil (mis. paling sedikit 1). Kotak tetap menampilkan
 *        yang diketik dan baru menulis angka yang sudah dibatasi saat ditinggalkan; `onChange` menerima angka itu.
 */
import { useLayoutEffect, useRef, useState } from "react";
import { isDecimalDraft, parseDecimal, tampilAngka, teksBaku } from "../utils/decimalInput";
import { isMasked, NOMINAL_MASK } from "../utils/formatters";
import { PESAN_TERTUTUP } from "../utils/isianTertutup";
import Button from "./Button";

const polos = (n) => tampilAngka(n).replace(/\./g, "");
/** Nilai yang dipegang pemanggil: angka atau teks baku dibaca bertitik desimal; teks berkoma menurut aturan ketikan. */
const dipegang = (v) => (v === "" ? NaN : /^-?\d+(\.\d+)?$/.test(v) ? Number(v) : parseDecimal(v));
/** Kosong dan nol dianggap nilai yang sama saat mengetik: pemanggil yang menyimpan "" sebagai 0 (atau 0 sebagai "") tidak
 *  menghapus "0," yang sedang diketik dan tidak menyisipkan 0 ke kotak yang baru dikosongkan. */
const nol = (v) => v === "" || Number(v) === 0;
const RAGU = /^-?[1-9]\d{0,2}\.\d{3}$/;
const KOSONG = { draf: null, src: null, asal: "" };

export default function DecimalInput({
  value, onChange, placeholder = "", className = "field", disabled = false,
  suffix = "", min = null, max = null, invalid = false, rapikan = null, onBlur, onFocus, ...rest
}) {
  const pegang = value === null || value === undefined ? "" : String(value);
  // `src` = nilai yang terakhir dikirim untuk `draf`. Selama pemanggil memegang angka itu, teks ketikan yang tampil.
  const [st, setSt] = useState(KOSONG);
  const [fokus, setFokus] = useState(false);
  const pilih = useRef(null);
  useLayoutEffect(() => { pilih.current?.select(); pilih.current = null; }, [fokus]);   // titik dilepas = teksnya ditulis ulang
  if (isMasked(value)) {   // G2-D — tidak tampil untuk akun ini: hanya dibaca, nilainya tidak berubah saat disimpan
    return <input {...rest} type="text" readOnly value={NOMINAL_MASK} title={PESAN_TERTUTUP} className={`${className} text-kn-text-2`} />;
  }
  const mengetik = st.src !== null && (st.src === pegang || (nol(st.src) && nol(pegang)));
  const n = mengetik ? (st.draf.trim() === "" ? NaN : parseDecimal(st.draf)) : dipegang(pegang);
  const text = mengetik ? st.draf : Number.isNaN(n) ? pegang : fokus ? polos(n) : tampilAngka(n);
  const bukanAngka = Number.isNaN(n) && /\d/.test(text);
  const bad = invalid || bukanAngka || (!Number.isNaN(n) && ((min !== null && n < Number(min)) || (max !== null && n > Number(max))));
  const id = rest["data-testid"];
  const asal = mengetik ? st.asal.trim() : "";
  const ragu = RAGU.test(asal);
  const sebutkan = ragu || (!Number.isNaN(n) && /[. ]|,\d{3}$/.test(asal) && !/[.,]$/.test(asal) && tampilAngka(n) !== asal);

  const kirim = (teks) => {
    const nilai = rapikan ? rapikan(teksBaku(teks)) : teksBaku(teks);
    setSt({ draf: teks, src: String(nilai), asal: teks });
    onChange?.(nilai);
  };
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
      onFocus={(e) => {
        if (mengetik && !Number.isNaN(n)) setSt({ ...st, draf: polos(n), asal: "" });
        if (text.includes(".")) pilih.current = e.currentTarget;
        setFokus(true);
        onFocus?.(e);
      }}
      onBlur={(e) => {
        if (rapikan && Number(st.src) !== n) setSt(KOSONG);   // dibatasi pemanggil: tulis angka yang berlaku
        else if (mengetik && !Number.isNaN(n)) setSt({ ...st, draf: tampilAngka(n) });
        setFokus(false);
        onBlur?.(e);
      }}
      onChange={(e) => {
        // "05" → "5"; satuan yang ikut ditempel ("1.400,5 kg") dan baris baru dari Excel dilepas.
        const next = e.target.value.replace(/^(-?)0+(?=\d)/, "$1").replace(/[\t\r\n]+$/, "").replace(/\s*[a-z%²³]+\.?$/i, "");
        // Teks yang belum selesai ("10,") boleh; huruf dan simbol lain diabaikan supaya tidak ikut terkirim.
        if (isDecimalDraft(next) && next !== text) kirim(next);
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
      {sebutkan && (
        <span role="status" data-testid={id ? `${id}-terbaca` : undefined} className="kn-terbaca block text-fs-12 tabular-nums text-kn-text-2">
          = {tampilAngka(n)}{suffix ? ` ${suffix}` : ""}
          {ragu && !disabled && (
            <Button kecil jenis="teks" className="ml-1" testId={id ? `${id}-pecahan` : undefined}
              onMouseDown={(e) => e.preventDefault()}   // kotaknya tidak ditinggalkan lebih dulu
              onClick={() => kirim(tampilAngka(Number(asal)))}>Maksudnya {tampilAngka(Number(asal))}</Button>
          )}
        </span>
      )}
      {mengetik && bukanAngka && (
        <span role="status" data-testid={id ? `${id}-belum-terbaca` : undefined} className="kn-terbaca block text-fs-12 text-kn-danger-text">
          Angkanya belum terbaca. Contoh: 1.400,5
        </span>
      )}
    </>
  );
}
