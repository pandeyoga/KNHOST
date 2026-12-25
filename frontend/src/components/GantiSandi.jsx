/**
 * GantiSandi — pemilik akun mengganti kata sandinya sendiri (keputusan D9). Satu jendela untuk komputer dan HP:
 *   · `KartuSandi`  → kotak di Profil Saya (komputer) dan Absen dan profil (HP);
 *   · `JendelaSandi` → jendelanya saja, dibuka dari baris "Ganti kata sandi" di tab Lainnya semua aplikasi HP.
 * Sesudah berhasil, perangkat lain keluar; perangkat ini tetap masuk.
 */
import { useEffect, useState } from "react";
import { KeyRound } from "lucide-react";
import axios, { API } from "../services/apiClient";
import useAturanSandi from "../hooks/useAturanSandi";
import { apiErrorText } from "../utils/apiError";
import { notifySuccess } from "../utils/feedback";
import Button from "./Button";
import FormModal from "./FormModal";
import { Kotak } from "./Kotak";

const KOSONG = { lama: "", baru: "", ulang: "" };

/** Alasan isian belum bisa dikirim, atau "" bila sudah benar. */
export function periksaSandi({ lama, baru, ulang }, minimal) {
  if (!lama) return "Isi kata sandi yang sekarang.";
  if (baru.length < minimal) return `Kata sandi baru minimal ${minimal} karakter.`;
  if (baru === lama) return "Kata sandi baru harus berbeda dari yang sekarang.";
  if (baru !== ulang) return "Ulangan kata sandi baru belum sama.";
  return "";
}

export function JendelaSandi({ open, onClose, user }) {
  const minimal = useAturanSandi(open);
  const [isi, setIsi] = useState(KOSONG);
  const [tampak, setTampak] = useState(false);
  const [sibuk, setSibuk] = useState(false);
  const [galat, setGalat] = useState("");
  useEffect(() => { if (open) { setIsi(KOSONG); setTampak(false); setGalat(""); } }, [open]);

  const simpan = async () => {
    const alasan = periksaSandi(isi, minimal);
    if (alasan) { setGalat(alasan); return; }
    setSibuk(true); setGalat("");
    try {
      const { data } = await axios.post(`${API}/auth/password`, { current_password: isi.lama, new_password: isi.baru });
      notifySuccess(data?.sessions_revoked > 0 ? `Kata sandi diganti. ${data.sessions_revoked} perangkat lain sudah keluar.` : "Kata sandi diganti.");
      onClose();
    } catch (e) { setGalat(apiErrorText(e, "Kata sandi belum diganti. Coba lagi.")); } finally { setSibuk(false); }
  };
  const kotak = (nama, label, lengkapi, ket) => (
    <label className="grid gap-1">
      <span className="form-label">{label}</span>
      <input className="field" type={tampak ? "text" : "password"} autoComplete={lengkapi} autoCapitalize="none" autoCorrect="off" spellCheck={false}
        value={isi[nama]} onChange={(e) => setIsi((s) => ({ ...s, [nama]: e.target.value }))} data-testid={`sandi-${nama}`} />
      {ket && <span className="text-fs-12 text-kn-text-2">{ket}</span>}
    </label>
  );
  return (
    <FormModal open={open} onClose={onClose} title="Ganti kata sandi" icon={KeyRound} size="sm" onSubmit={simpan} submitLabel="Ganti kata sandi"
      busy={sibuk} error={galat} testId="ganti-sandi">
      <div className="grid gap-3">
        {kotak("lama", "Kata sandi sekarang", "current-password")}
        {kotak("baru", "Kata sandi baru", "new-password", `Minimal ${minimal} karakter`)}
        {kotak("ulang", "Ulangi kata sandi baru", "new-password")}
        <Button jenis="teks" kecil className="justify-self-start" onClick={() => setTampak((v) => !v)} testId="sandi-tampilkan">{tampak ? "Sembunyikan kata sandi" : "Tampilkan kata sandi"}</Button>
        <p className="text-fs-13 text-kn-text-2">Perangkat lain yang memakai akun ini akan keluar dan harus masuk lagi.</p>
        {/* Untuk pengelola sandi peramban: akun mana yang sandinya diganti. Paling akhir supaya fokus awal ke isian pertama. */}
        <input type="text" autoComplete="username" value={user?.email || ""} readOnly tabIndex={-1} aria-hidden="true" className="sr-only" />
      </div>
    </FormModal>
  );
}

export function KartuSandi({ user }) {
  const [buka, setBuka] = useState(false);
  return (
    <Kotak judul="Kata sandi" testId="kartu-sandi">
      <p className="text-fs-13 text-kn-text-2">Ganti bila pernah diketahui orang lain atau sudah lama dipakai.</p>
      <Button icon={KeyRound} className="mt-3" onClick={() => setBuka(true)} testId="ganti-sandi-buka">Ganti kata sandi</Button>
      <JendelaSandi open={buka} onClose={() => setBuka(false)} user={user} />
    </Kotak>
  );
}
