/**
 * BerlakuSejakModal — G3-B (perbaikan putaran 1, I3; keputusan lead): dialog simpan untuk SETIAP pengaturan
 * BERTANGGAL (PPN, BPJS, lembur, denda, PPh 21, komisi…). Nilai bertanggal dibaca menurut tanggal dokumennya, jadi nilai
 * yang disimpan tidak berlaku untuk dokumen bertanggal sebelum tanggal berlakunya — perubahan perilaku ini harus terlihat
 * saat menyimpan, bukan hanya di tooltip.
 *
 * Isi: ringkasan perubahan (dari → ke, untuk siapa), dampak (kunci berisiko tinggi), isian "Berlaku sejak" (bawaan hari
 * ini, WIB) + tombol cepat "Hari ini" / "Awal bulan ini", dan kalimat "Dokumen bertanggal sebelum tanggal ini tetap
 * memakai nilai lama". `onConfirm(tanggal, opsi)` menerima `TTTT-BB-HH` (server: awal hari itu WIB).
 *
 * Tinjauan akhir G3 (B-I1) — baris bertanggal berlaku "sejak X sampai baris berikutnya di lapisan itu". Dengan
 * `pratinjau` ({ key, scope_type, scope_id, ctx, value }) dialog bertanya ke server (`GET /config/explain?at=`) setiap
 * tanggal berubah: "dari" = nilai PADA tanggal itu (bukan nilai sekarang), dan nilai lain yang sudah berlaku sesudah
 * tanggal itu. Bila ada, dialog memperingatkan bahwa nilai baru hanya berlaku X sampai sebelum T, dan Simpan baru bisa
 * ditekan sesudah memilih: "Berlakukan juga sejak T" (`opsi.juga_sejak` = tanggal titik-titik itu: satu baris lagi per
 * titik, nilai sama) atau "Hanya X sampai sebelum T". Jadwal masa depan hanya disebut (tidak ditimpa).
 */
import { useEffect, useState } from "react";
import { AlertTriangle, CalendarClock } from "lucide-react";
import FormModal from "../../../components/FormModal";
import KNDatePicker from "@/components/KNDatePicker";
import { formatDate, formatDateTime, formatTime, todayWib } from "../../../utils/formatters";
import { configApi } from "./configApi";

export const KALIMAT_TANGGAL = "Dokumen bertanggal sebelum tanggal ini tetap memakai nilai lama.";
/** `TTTT-BB-01` bulan berjalan (WIB). */
export const awalBulanIni = () => `${todayWib().slice(0, 7)}-01`;

/** Saat "berlaku sejak" untuk dibaca orang. Tanggal saja / teks tanpa zona = jam dinding WIB (sama dengan server
 *  `_as_dt`); dulu `formatDateTime("2027-01-01")` membaca UTC sehingga jadwal 00.00 WIB tertulis "07.00 WIB" (B-M1).
 *  Tepat tengah malam WIB → tanggal saja. */
export function waktuBerlaku(ef) {
  const t = String(ef || "").trim();
  if (!t) return "—";
  const iso = /^\d{4}-\d{2}-\d{2}$/.test(t) ? `${t}T00:00:00+07:00`
    : /T\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(t) ? `${t}+07:00` : t;
  return formatTime(iso).startsWith("00.00") ? formatDate(iso) : formatDateTime(iso);
}

const sama = (a, b) => JSON.stringify(a) === JSON.stringify(b);

/** Titik ubah sesudah tanggal yang MENGGANTI nilai baru (nilai lain / dicabut) — yang membatasi berlakunya. */
export function titikPenutup(tertutup = [], nilaiBaru) {
  return (tertutup || []).filter((t) => t.cleared || !sama(t.value, nilaiBaru));
}

/** Pesan sesudah simpan kunci bertanggal: rentang sebenarnya dari respons server (`saved[0].berlaku_sampai`). */
export function pesanTersimpanBertanggal(tanggal, baris, format = (v) => String(v)) {
  const sampai = baris?.berlaku_sampai;
  if (!sampai) {
    return `Tersimpan. Berlaku untuk dokumen bertanggal mulai ${formatDate(tanggal)}; dokumen sebelum `
      + "tanggal itu tetap memakai nilai lama.";
  }
  const t = waktuBerlaku(sampai.effective_from);
  const lanjut = sampai.cleared ? "mengikuti nilai grup" : `tetap ${format(sampai.value)}`;
  return `Tersimpan. Berlaku untuk dokumen bertanggal ${formatDate(tanggal)} sampai sebelum ${t}; dokumen sebelum `
    + `${formatDate(tanggal)} tetap memakai nilai lama, sejak ${t} ${lanjut}.`;
}

export default function BerlakuSejakModal({
  open, label = "", dari = "", ke = "", untuk = "", dampak = "", awal = "", busy = false, onCancel, onConfirm,
  testId = "cfg-berlaku", pratinjau = null, format = (v) => String(v ?? "—"),
}) {
  const hariIni = todayWib();
  const [tanggal, setTanggal] = useState(awal || hariIni);
  const [pv, setPv] = useState(null);
  const [pilih, setPilih] = useState("");
  useEffect(() => { if (open) setTanggal(awal || todayWib()); }, [open, awal]);
  const pKey = pratinjau?.key || "";
  const pScope = `${pratinjau?.scope_type || "global"}|${pratinjau?.scope_id || ""}`;
  const pEnt = pratinjau?.ctx?.entity_id || "";
  const pLoc = pratinjau?.ctx?.location_id || "";
  useEffect(() => {
    setPv(null); setPilih("");
    if (!open || !pKey || !tanggal) return undefined;
    let batal = false;
    (async () => {
      try {
        const [st, sid] = pScope.split("|");
        const res = await configApi.pratinjauBerlaku({ key: pKey, at: tanggal, scope_type: st, scope_id: sid,
          ...(pEnt ? { entity_id: pEnt } : {}), ...(pLoc ? { location_id: pLoc } : {}) });
        if (!batal) setPv(res || null);
      } catch (e) { if (!batal) setPv(null); }   // pratinjau gagal → dialog seperti sebelumnya (server tetap jujur)
    })();
    return () => { batal = true; };
  }, [open, pKey, pScope, pEnt, pLoc, tanggal]);

  const mundur = tanggal && tanggal < hariIni;
  const nanti = tanggal && tanggal > hariIni;
  const penutup = pratinjau ? titikPenutup(pv?.tertutup_sesudah, pratinjau.value) : [];
  const sudahBerlaku = penutup.filter((t) => !t.terjadwal);
  const terjadwal = penutup.filter((t) => t.terjadwal);
  const pertama = penutup[0];
  const nilaiT = (t) => (t.cleared ? "ikut nilai grup" : format(t.value));
  const dariTeks = pv && "dari" in pv ? format(pv.dari) : dari;
  const wajibPilih = sudahBerlaku.length > 0;
  const kirim = () => onConfirm(tanggal, pilih === "juga" ? { juga_sejak: sudahBerlaku.map((t) => t.effective_from) } : {});
  return (
    <FormModal open={open} onClose={onCancel} title={`Simpan “${label}”`} icon={CalendarClock} size="sm"
      subtitle="Pengaturan ini mengikuti tanggal dokumen" testId={testId}
      onSubmit={kirim} submitLabel="Simpan" busy={busy} submitDisabled={!tanggal || (wajibPilih && !pilih)}
      submitTestId={`${testId}-save`} cancelTestId={`${testId}-cancel`}>
      <div className="space-y-3">
        <p className="text-fs-13" data-testid={`${testId}-change`}>
          {mundur && pv ? <>Pada {formatDate(tanggal)}: </> : <>Akan berubah: </>}
          <b>{dariTeks}</b> → <b>{ke}</b>{untuk ? <> untuk <b>{untuk}</b></> : null}.
        </p>
        {dampak ? <p className="cfg-hint-sm" data-testid={`${testId}-impact`}>{dampak}</p> : null}
        <label className="block">
          <span className="field-label">Berlaku sejak *</span>
          <KNDatePicker value={tanggal} onChange={(v) => setTanggal(v || "")} clearable={false}
            data-testid={`${testId}-date`} />
        </label>
        <div className="cfg-edit-actions">
          <button type="button" className="btn-secondary btn-sm" onClick={() => setTanggal(hariIni)}
            data-testid={`${testId}-today`}>Hari ini</button>
          <button type="button" className="btn-secondary btn-sm" onClick={() => setTanggal(awalBulanIni())}
            data-testid={`${testId}-month`}>Awal bulan ini</button>
        </div>
        <p className="cfg-dirty-line" data-testid={`${testId}-note`}><b>{KALIMAT_TANGGAL}</b></p>
        {wajibPilih ? (
          <div className="cfg-override-box" role="alert" data-testid={`${testId}-tertutup`}>
            <p className="text-fs-13">
              <AlertTriangle size={13} aria-hidden="true" /> Sudah ada nilai <b>{nilaiT(sudahBerlaku[0])}</b> yang berlaku
              sejak {waktuBerlaku(sudahBerlaku[0].effective_from)}. Nilai baru hanya berlaku {formatDate(tanggal)} sampai
              sebelum {waktuBerlaku(sudahBerlaku[0].effective_from)}; sejak tanggal itu tetap {nilaiT(sudahBerlaku[0])}.
              {sudahBerlaku.length > 1
                ? ` Sesudahnya masih ada ${sudahBerlaku.length - 1} perubahan lain yang sudah berlaku.` : ""}
            </p>
            <label className="block text-fs-13" data-testid={`${testId}-juga`}>
              <input type="radio" name={`${testId}-pilih`} checked={pilih === "juga"} onChange={() => setPilih("juga")}
                data-testid={`${testId}-juga-input`} />{" "}
              Berlakukan <b>{ke}</b> juga sejak {waktuBerlaku(sudahBerlaku[0].effective_from)}
              {sudahBerlaku.length > 1 ? ` dan menggantikan ${sudahBerlaku.length - 1} perubahan sesudahnya` : ""}
            </label>
            <label className="block text-fs-13" data-testid={`${testId}-celah`}>
              <input type="radio" name={`${testId}-pilih`} checked={pilih === "celah"} onChange={() => setPilih("celah")}
                data-testid={`${testId}-celah-input`} />{" "}
              Hanya {formatDate(tanggal)} sampai sebelum {waktuBerlaku(sudahBerlaku[0].effective_from)}; sesudahnya tetap
              {" "}{nilaiT(sudahBerlaku[0])}
            </label>
          </div>
        ) : null}
        {!wajibPilih && terjadwal.length ? (
          <p className="cfg-hint-sm" data-testid={`${testId}-terjadwal-ada`}>
            Sudah terjadwal {nilaiT(terjadwal[0])} mulai {waktuBerlaku(terjadwal[0].effective_from)}: nilai baru berlaku
            sampai sebelum tanggal itu.
          </p>
        ) : null}
        {mundur ? (
          <p className="cfg-hint-sm" data-testid={`${testId}-mundur`}>
            Tanggal mundur: dokumen bertanggal sejak {formatDate(tanggal)}
            {pertama && pilih !== "juga" ? ` sampai sebelum ${waktuBerlaku(pertama.effective_from)}` : ""} yang dihitung
            ulang (slip gaji, nota denda, tagihan) memakai nilai baru.
          </p>
        ) : null}
        {nanti ? (
          <p className="cfg-hint-sm" data-testid={`${testId}-nanti`}>
            Terjadwal: nilai baru mulai dipakai untuk dokumen bertanggal {formatDate(tanggal)} dan sesudahnya.
          </p>
        ) : null}
      </div>
    </FormModal>
  );
}
