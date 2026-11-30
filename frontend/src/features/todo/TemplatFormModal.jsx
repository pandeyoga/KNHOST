// G4-E (N5-1) — Templat tugas berulang: jadwal sederhana (harian / mingguan / bulanan) dan penerima (akun tertentu atau semua
// pemegang izin). Izin server: `task.template_manage`.
import { useEffect, useState } from "react";
import { Repeat } from "lucide-react";
import FormModal from "../../components/FormModal";
import KNSelect from "../../components/KNSelect";
import { apiErrorText } from "../../utils/apiError";
import { buatTemplat, daftarOrang, HARI, PRIORITAS } from "./todoApi";

//: Izin yang umum dijadikan sasaran rutinitas (pemegang izin, bukan nama peran). `resource.action` harus dikenal server.
const IZIN = [
  { value: "cash.create", label: "Mencatat kas (Kasir)" },
  { value: "cash.approve", label: "Menyetujui kas (Keuangan)" },
  { value: "tax_remittance.create", label: "Setor pajak" },
  { value: "order.confirm", label: "Memverifikasi pesanan (Admin Sales)" },
  { value: "wms.scan", label: "Pekerjaan gudang" },
];

export default function TemplatFormModal({ onClose, onDone }) {
  const [f, setF] = useState({ title: "", note: "", priority: "normal", jenis: "harian", hari_minggu: 0, tanggal: "1",
    tenggat_hari: 0, perlu_periksa: false, target: "akun", user_ids: [], izin: IZIN[0].value });
  const [orang, setOrang] = useState([]);
  const [loaded, setLoaded] = useState(false);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState("");
  const set = (k, v) => setF((x) => ({ ...x, [k]: v }));
  useEffect(() => {
    let hidup = true;
    daftarOrang().then((j) => { if (hidup) { setOrang(j.items || []); setLoaded(true); } }).catch((e) => { if (hidup) setErr(apiErrorText(e, "Daftar orang gagal dimuat.")); });
    return () => { hidup = false; };
  }, []);
  const submit = async () => {
    setErr("");
    if (!f.title.trim()) { setErr("Judul tugas wajib diisi."); return; }
    if (f.target === "akun" && f.user_ids.length === 0) { setErr("Pilih minimal satu orang penerima."); return; }
    const jadwal = f.jenis === "harian" ? { jenis: "harian" }
      : f.jenis === "mingguan" ? { jenis: "mingguan", hari_minggu: Number(f.hari_minggu) }
        : { jenis: "bulanan", tanggal: f.tanggal === "akhir_bulan" ? "akhir_bulan" : Number(f.tanggal) };
    const [resource, action] = f.izin.split(".");
    const target = f.target === "akun" ? { jenis: "akun", user_ids: f.user_ids } : { jenis: "izin", resource, action };
    setBusy(true);
    try {
      onDone?.(await buatTemplat({ title: f.title.trim(), note: f.note, priority: f.priority, jadwal, target,
        tenggat_hari: Number(f.tenggat_hari) || 0, perlu_periksa: f.perlu_periksa }));
    } catch (e) { setErr(apiErrorText(e, "Templat belum bisa disimpan.")); } finally { setBusy(false); }
  };
  return (
    <FormModal open onClose={onClose} size="md" icon={Repeat} testId="templat-form" busy={busy} error={err}
      title="Templat tugas berulang" subtitle="Sistem membuat tugasnya sendiri tiap periode untuk setiap penerima."
      onSubmit={submit} submitLabel="Simpan templat" submitTestId="templat-form-save">
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="text-fs-12 font-semibold sm:col-span-2">Judul tugas
          <input className="field mt-1" maxLength={200} data-testid="templat-title" value={f.title}
            onChange={(e) => set("title", e.target.value)} placeholder="mis. Setor kas sore" />
        </label>
        <div className="text-fs-12 font-semibold">Jadwal
          <KNSelect data-testid="templat-jenis" aria-label="Jadwal" className="field mt-1" value={f.jenis}
            options={[{ value: "harian", label: "Setiap hari" }, { value: "mingguan", label: "Tiap minggu" }, { value: "bulanan", label: "Tiap bulan" }]}
            onValueChange={(v) => set("jenis", v || "harian")} />
        </div>
        {f.jenis === "mingguan" && (
          <div className="text-fs-12 font-semibold">Hari
            <KNSelect data-testid="templat-hari" aria-label="Hari" className="field mt-1" value={String(f.hari_minggu)}
              options={HARI.map((h, i) => ({ value: String(i), label: h }))} onValueChange={(v) => set("hari_minggu", v || "0")} />
          </div>
        )}
        {f.jenis === "bulanan" && (
          <div className="text-fs-12 font-semibold">Tanggal
            <KNSelect data-testid="templat-tanggal" aria-label="Tanggal" className="field mt-1" value={f.tanggal}
              options={[...Array.from({ length: 28 }, (_, i) => ({ value: String(i + 1), label: `Tanggal ${i + 1}` })),
                { value: "akhir_bulan", label: "Akhir bulan" }]} onValueChange={(v) => set("tanggal", v || "1")} />
          </div>
        )}
        <label className="text-fs-12 font-semibold">Tenggat (hari sesudah jadwal)
          <input className="field mt-1" type="number" min={0} max={90} data-testid="templat-tenggat" value={f.tenggat_hari}
            onChange={(e) => set("tenggat_hari", e.target.value)} />
        </label>
        <div className="text-fs-12 font-semibold">Prioritas
          <KNSelect data-testid="templat-prioritas" aria-label="Prioritas" className="field mt-1" value={f.priority}
            options={PRIORITAS} onValueChange={(v) => set("priority", v || "normal")} />
        </div>
        <div className="text-fs-12 font-semibold sm:col-span-2">Penerima
          <KNSelect data-testid="templat-target" aria-label="Penerima" className="field mt-1" value={f.target}
            options={[{ value: "akun", label: "Orang tertentu" }, { value: "izin", label: "Semua pemegang izin tertentu" }]}
            onValueChange={(v) => set("target", v || "akun")} />
        </div>
        {f.target === "akun" ? (
          <div className="text-fs-12 font-semibold sm:col-span-2" data-testid="templat-orang">Pilih orang
            <div className="mt-1 grid max-h-40 gap-1 overflow-y-auto rounded-lg border border-kn-field-border p-2">
              {orang.map((o) => (
                <label key={o.id} className="flex items-center gap-2 text-fs-13 font-normal">
                  <input type="checkbox" data-testid={`templat-orang-${o.id}`} checked={f.user_ids.includes(o.id)}
                    onChange={(e) => set("user_ids", e.target.checked ? [...f.user_ids, o.id] : f.user_ids.filter((x) => x !== o.id))} />
                  {o.name}
                </label>
              ))}
              {loaded && orang.length === 0 && <span className="font-normal text-kn-text-2">Tidak ada orang yang bisa dipilih.</span>}
            </div>
          </div>
        ) : (
          <div className="text-fs-12 font-semibold sm:col-span-2">Pemegang izin
            <KNSelect data-testid="templat-izin" aria-label="Pemegang izin" className="field mt-1" value={f.izin}
              options={IZIN} onValueChange={(v) => set("izin", v || IZIN[0].value)} />
          </div>
        )}
      </div>
    </FormModal>
  );
}
