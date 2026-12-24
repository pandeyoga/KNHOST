/**
 * PenyimpananFotoPanel (G9-A) — Pengaturan › Sistem › Integrasi & Audit, bagian "Penyimpanan foto".
 *
 * Foto bawaannya disimpan di server. Di sini pemilik mengisi kunci Cloudflare R2, menguji sambungannya, menghidupkannya,
 * memindahkan foto lama, lalu mengosongkan salinan di server. Kunci rahasia hanya-tulis: server tidak pernah mengirimnya.
 * Nama isian mengikuti layar Cloudflare apa adanya supaya mudah dicocokkan. Wewenang: `integration.manage`.
 */
import { useEffect, useRef, useState } from "react";
import { Check, X } from "lucide-react";
import axios, { API } from "../../services/apiClient";
import { askConfirm } from "../../services/confirmService";
import apiErrorText from "../../utils/apiError";
import { notifySuccess } from "../../utils/feedback";
import { formatDateTime, formatQty } from "../../utils/formatters";
import Button from "../../components/Button";
import ResponsiveTable from "../../components/ResponsiveTable";
import LayananBagian, { Isian } from "./LayananBagian";

const ALAMAT = `${API}/admin/integrations/penyimpanan-foto`;
const kosong = { account_id: "", bucket: "", access_key_id: "", secret_access_key: "" };
const ISIAN = [
  { k: "account_id", label: "Account ID", hint: "Di Cloudflare: R2 Object Storage, bagian Account Details di sebelah kanan. 32 huruf dan angka." },
  { k: "bucket", label: "Bucket", hint: "Nama bucket yang dibuat di R2 Object Storage." },
  { k: "access_key_id", label: "Access Key ID", hint: "Tampil sesudah membuat API token di R2 Object Storage, Manage API Tokens." },
  { k: "secret_access_key", label: "Secret Access Key", rahasia: true },
];

/** 1.536.000 → "1,5 MB". */
export function tulisUkuran(byte) {
  const n = Number(byte) || 0;
  if (n >= 1073741824) return `${formatQty(Math.round(n / 107374182.4) / 10)} GB`;
  if (n >= 1048576) return `${formatQty(Math.round(n / 104857.6) / 10)} MB`;
  return n ? `${formatQty(Math.max(1, Math.round(n / 1024)))} KB` : "0 KB";
}
const jumlah = (n, ukuran) => (n ? `${formatQty(n)} foto, ${tulisUkuran(ukuran)}` : "Tidak ada");

function keadaan(d) {
  if (!d) return {};
  if (!d.rahasia_terbaca) return { tone: "danger", label: "Kunci perlu diisi ulang" };
  if (d.aktif) return { tone: "success", label: "Hidup, foto baru ke Cloudflare" };
  if (d.pernah_hidup) return { tone: "warning", label: "Dimatikan, foto baru ke server" };
  if (d.lengkap) return { tone: "neutral", label: d.teruji_pada ? "Siap dihidupkan" : "Belum diuji" };
  return { tone: "neutral", label: "Mati, foto di server" };
}

export default function PenyimpananFotoPanel() {
  const [d, setD] = useState(null);
  const [form, setForm] = useState(kosong);
  const [loading, setLoading] = useState(true);
  const [sibuk, setSibuk] = useState("");
  const [err, setErr] = useState("");
  const [errPindah, setErrPindah] = useState("");
  const [uji, setUji] = useState(null);
  const hidup = useRef(true);

  function isi(x) {
    setD(x);
    setForm({ account_id: x.account_id, bucket: x.bucket, access_key_id: x.access_key_id, secret_access_key: "" });
  }
  async function load() {
    setLoading(true);
    try { isi((await axios.get(ALAMAT)).data); setErr(""); }
    catch (e) { setErr(apiErrorText(e, "Pengaturan penyimpanan foto belum bisa dimuat.")); }
    finally { setLoading(false); }
  }
  useEffect(() => { hidup.current = true; load(); return () => { hidup.current = false; }; }, []); // eslint-disable-line

  // Selama pemindahan berjalan angkanya disegarkan sendiri; isian yang sedang diketik tidak disentuh.
  const p = d?.pemindahan;
  const berjalan = !!p?.berjalan;
  useEffect(() => {
    if (!berjalan) return undefined;
    const t = setInterval(async () => {
      try { const { data } = await axios.get(ALAMAT); if (hidup.current) setD(data); } catch { /* dicoba lagi 3 detik kemudian */ }
    }, 3000);
    return () => clearInterval(t);
  }, [berjalan]);

  async function kerja(nama, aksi, pesan, taruhGalat = setErr) {
    setSibuk(nama); setErr(""); setErrPindah("");
    try { await aksi(); } catch (e) { taruhGalat(apiErrorText(e, pesan)); } finally { setSibuk(""); }
  }
  const berubah = !!d && (["account_id", "bucket", "access_key_id"].some((k) => form[k].trim() !== d[k]) || !!form.secret_access_key.trim());
  const simpan = () => kerja("simpan", async () => {
    const kirim = Object.fromEntries(Object.entries(form).map(([k, v]) => [k, v.trim()]).filter(([k, v]) => v && v !== d[k]));
    isi((await axios.put(ALAMAT, kirim)).data); setUji(null); notifySuccess("Pengaturan penyimpanan foto disimpan");
  }, "Pengaturan belum tersimpan.");
  const cobaSambungan = () => kerja("uji", async () => {
    const { data } = await axios.post(`${ALAMAT}/uji`); setUji(data);
    const baru = (await axios.get(ALAMAT)).data; setD(baru);
  }, "Uji sambungan belum bisa dijalankan.");
  const nyalakan = (aktif) => kerja("aktif", async () => {
    const ya = await askConfirm(aktif
      ? { title: "Hidupkan penyimpanan di Cloudflare?", message: "Foto baru dari jenis yang dipilih disimpan di Cloudflare. Foto lama tetap di server sampai dipindahkan.", confirmLabel: "Hidupkan" }
      : { title: "Matikan penyimpanan di Cloudflare?", message: "Foto baru kembali disimpan di server. Foto yang sudah di Cloudflare tetap bisa dibuka, jadi bucket dan kuncinya jangan dihapus.", confirmLabel: "Matikan" });
    if (!ya) return;
    setD((await axios.post(`${ALAMAT}/aktif`, { aktif })).data);
    notifySuccess(aktif ? "Penyimpanan di Cloudflare dihidupkan" : "Penyimpanan di Cloudflare dimatikan");
  }, aktif ? "Belum bisa dihidupkan." : "Belum bisa dimatikan.");
  const pilihJenis = (id, ya) => kerja("jenis", async () => {
    const jenis = d.jenis.filter((j) => (j.id === id ? ya : j.dipilih)).map((j) => j.id);
    setD((await axios.put(ALAMAT, { jenis })).data);
  }, "Pilihan jenis belum tersimpan.", setErrPindah);
  const pindahkan = () => kerja("pindah", async () => {
    await axios.post(`${ALAMAT}/pindahkan`);
    setD((await axios.get(ALAMAT)).data);
  }, "Foto lama belum bisa dipindahkan.", setErrPindah);
  const kosongkan = () => kerja("kosongkan", async () => {
    const ya = await askConfirm({
      title: `Hapus ${formatQty(p.di_server)} salinan foto di server?`, danger: true, confirmLabel: "Kosongkan",
      message: `Foto ini (${tulisUkuran(p.di_server_ukuran)}) sudah ada di Cloudflare dan dicocokkan sekali lagi satu per satu sebelum dihapus dari server. Sesudah ini foto hanya ada di Cloudflare dan tidak ikut cadangan harian server.`,
    });
    if (!ya) return;
    await axios.post(`${ALAMAT}/kosongkan`);
    setD((await axios.get(ALAMAT)).data);
  }, "Salinan di server belum bisa dikosongkan.", setErrPindah);

  const k = keadaan(d);
  const bisaPindah = d ? d.jenis.filter((j) => j.boleh) : [];
  const tetap = d ? d.jenis.filter((j) => !j.boleh) : [];
  const belumPindah = bisaPindah.filter((j) => j.dipilih).reduce((n, j) => n + (j.belum_pindah || 0), 0);   // belum pernah diminta pindah
  const total = p ? p.terkirim + p.menunggu : 0;
  const persen = total ? Math.floor((p.terkirim / total) * 100) : 0;
  const siap = !!d?.lengkap && !berubah;
  const kolom = [
    { key: "nama", header: "Jenis", mobile: "title" },
    { key: "server", header: "Di server", align: "right", render: (j) => jumlah(j.server, j.server_ukuran), priority: 1 },
    { key: "awan", header: "Di Cloudflare", align: "right", render: (j) => jumlah(j.awan, j.awan_ukuran), priority: 2 },
  ];
  return (
    <div className="grid gap-5">
      <LayananBagian testId="foto-awan-panel" judul="Penyimpanan foto" keadaan={k.label} tone={k.tone} keadaanTestId="foto-awan-keadaan"
        guna="Foto disimpan di server. Bila tempat di server mulai penuh, foto bisa disimpan di Cloudflare R2. Tanpa kunci di bawah, tidak ada yang berubah."
        loading={!d} err={err} onRetry={!d && !loading ? load : undefined} onTutupErr={() => setErr("")} errTestId="foto-awan-galat">
        {d && !d.pengaman_kunci ? <p className="cfg-pita warn" data-testid="foto-awan-pengaman">Pengaman kunci di server belum dipasang, jadi kunci Cloudflare akan tersimpan tanpa diacak. Minta pemasang server mengisinya dulu.</p> : null}
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          {ISIAN.map((f) => (
            <Isian key={f.k} label={f.label} hintTestId={`foto-awan-${f.k}-hint`} hint={f.rahasia
              ? `${d?.punya_rahasia ? "Sudah terisi" : "Belum terisi"}. Cloudflare menampilkannya sekali saja saat token dibuat; di sini tidak pernah ditampilkan lagi.` : f.hint}>
              <input className="field" data-testid={`foto-awan-${f.k}`} aria-label={f.label} type={f.rahasia ? "password" : "text"} autoComplete={f.rahasia ? "new-password" : "off"}
                autoCapitalize="none" spellCheck={false} value={form[f.k]} onChange={(e) => setForm((s) => ({ ...s, [f.k]: e.target.value }))}
                placeholder={f.rahasia && d?.punya_rahasia ? "Isi untuk mengganti" : ""} />
            </Isian>
          ))}
        </div>
        <div className="flex flex-wrap gap-2">
          <Button jenis={berubah || !d?.lengkap ? "utama" : "biasa"} testId="foto-awan-simpan" sibuk={sibuk === "simpan"} disabled={!berubah || !!sibuk} onClick={simpan}>Simpan</Button>
          <Button jenis={siap && !d.teruji_pada ? "utama" : "biasa"} testId="foto-awan-uji" sibuk={sibuk === "uji"} disabled={!siap || !!sibuk} onClick={cobaSambungan}>Uji sambungan</Button>
          {d?.aktif ? <Button testId="foto-awan-matikan" disabled={!!sibuk} onClick={() => nyalakan(false)}>Matikan</Button>
            : <Button jenis={siap && d.teruji_pada ? "utama" : "biasa"} testId="foto-awan-hidupkan" disabled={!siap || !d.teruji_pada || !!sibuk} onClick={() => nyalakan(true)}>Hidupkan</Button>}
        </div>
        {uji ? (
          <div className="grid gap-1 text-fs-13" data-testid="foto-awan-hasil-uji" role="status">
            {uji.langkah.map((l) => (
              <span key={l.nama} className={`flex items-center gap-2 ${l.ok ? "text-kn-success-text" : "text-kn-danger-text"}`}>
                {l.ok ? <Check size={14} aria-hidden="true" /> : <X size={14} aria-hidden="true" />}{l.nama} {l.ok ? "berhasil" : "gagal"}
              </span>
            ))}
            <p className={uji.ok ? "text-kn-text-2" : "text-kn-danger-text"}>{uji.ok ? "Sambungan ke Cloudflare berjalan." : uji.sebab}</p>
          </div>
        ) : d?.teruji_pada ? <p className="text-fs-13 text-kn-text-2" data-testid="foto-awan-teruji">Uji sambungan terakhir lulus {formatDateTime(d.teruji_pada)}.</p> : null}
      </LayananBagian>

      {d ? (
        <LayananBagian testId="foto-awan-jenis" judul="Jenis foto yang disimpan di Cloudflare"
          guna="Hanya jenis yang dicentang yang dikirim ke Cloudflare."
          err={errPindah} onTutupErr={() => setErrPindah("")} errTestId="foto-awan-pindah-galat">
          <ResponsiveTable testId="foto-awan-jenis-tabel" rows={bisaPindah} rowKey="id" what="jenis foto" columns={kolom}
            actions={(j) => (
              <label className="inline-flex min-h-[44px] cursor-pointer items-center gap-2 text-fs-13 sm:min-h-0">
                <input type="checkbox" className="h-5 w-5 sm:h-4 sm:w-4" checked={j.dipilih} disabled={!!sibuk} data-testid={`foto-awan-pilih-${j.id}`}
                  onChange={(e) => pilihJenis(j.id, e.target.checked)} />
                Simpan di Cloudflare
              </label>
            )} />
          {tetap.length ? (
            <p className="text-fs-13 text-kn-text-2" data-testid="foto-awan-tetap">
              Tetap di server, karena berisi data pribadi atau bukti uang dan Cloudflare tidak punya tempat penyimpanan di Indonesia: {tetap.map((j) => j.nama).join("; ")}.
            </p>
          ) : null}
          {d.pernah_hidup ? (
            <>
              <div className="grid gap-1">
                <p className="text-fs-13" data-testid="foto-awan-kemajuan" role="status">
                  {!total ? "Belum ada foto di Cloudflare."
                    : p.menunggu ? `${formatQty(p.terkirim)} dari ${formatQty(total)} foto sudah di Cloudflare${berjalan ? ", sedang dikirim." : ". Sisanya dikirim otomatis tiap 10 menit."}`
                      : `${belumPindah ? "" : "Semua "}${formatQty(total)} foto sudah di Cloudflare.${p.kosongkan ? ` ${formatQty(p.kosongkan)} salinan di server sedang dihapus.` : ""}`}
                  {belumPindah ? ` ${formatQty(belumPindah)} foto lama masih di server saja.` : ""}
                </p>
                {total ? (
                  <div className="h-2 w-full overflow-hidden rounded bg-kn-neutral-soft" role="progressbar" aria-label="Kemajuan pemindahan foto" aria-valuemin={0} aria-valuemax={100} aria-valuenow={persen}>
                    <div className="h-full bg-kn-action" style={{ width: `${persen}%` }} />
                  </div>
                ) : null}
              </div>
              <div className="flex flex-wrap gap-2">
                <Button jenis={d.aktif && belumPindah ? "utama" : "biasa"} testId="foto-awan-pindahkan" sibuk={sibuk === "pindah"}
                  disabled={!d.aktif || berjalan || !!sibuk || !(belumPindah || p.menunggu)} onClick={pindahkan}>Pindahkan foto lama</Button>
                <Button jenis="bahaya" testId="foto-awan-kosongkan" sibuk={sibuk === "kosongkan"} disabled={!d.aktif || berjalan || !!sibuk || !p.di_server}
                  onClick={kosongkan}>Kosongkan salinan di server</Button>
              </div>
              <p className="text-fs-13 text-kn-text-2">Memindahkan tidak menghapus apa pun di server. Foto yang dihapus pengguna masih disimpan {formatQty(d.lama_simpan_hari)} hari di Cloudflare.</p>
              {d.gagal.length ? (
                <div className="grid gap-2">
                  <h4 className="text-fs-13 font-bold" data-testid="foto-awan-gagal-judul">{formatQty(p.gagal_jumlah)} foto belum berhasil{p.gagal_jumlah > d.gagal.length ? `, ${d.gagal.length} terbaru ditampilkan` : ""}</h4>
                  <ResponsiveTable testId="foto-awan-gagal" rows={d.gagal} rowKey="berkas" what="foto" columns={[
                    { key: "jenis", header: "Jenis", mobile: "title" }, { key: "berkas", header: "Berkas", mobile: "subtitle" },
                    { key: "sebab", header: "Sebab", wrap: true, mobileWrap: true, priority: 1 }]} />
                </div>
              ) : null}
            </>
          ) : null}
        </LayananBagian>
      ) : null}
    </div>
  );
}
