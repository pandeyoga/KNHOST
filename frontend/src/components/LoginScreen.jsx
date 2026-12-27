import { useRef, useState } from "react";
import { Layers3, ShieldCheck } from "lucide-react";

// Tombol masuk cepat akun contoh: hanya di pengembangan dan uji, lewat penanda yang namanya sama dengan penanda server
// (`KN_DEMO_DATA`) dan bawaannya mati. Penandanya dibaca saat build (`craco.config.js`), jadi sandi contoh tidak ikut ke
// berkas yang dipasang. Dijaga `scripts/guardrails/verify_akun_contoh.py`.
const contoh = process.env.REACT_APP_KN_DEMO_DATA === "true" ? require("../config/akunContoh") : null;

/**
 * LoginScreen — role-based auth entry. Extracted from CoreWidgets.jsx so the
 * shared layout primitives stay free of form/grid markup (KN_02 modularity).
 */
export function LoginScreen({ onLogin, notice }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [sibuk, setSibuk] = useState(false);
  const berjalan = useRef(false);
  // Isian dibaca dari formulirnya: isian yang diisi penyimpan sandi peramban belum tentu sampai ke `state`. Yang masih kosong tidak
  // dikirim, supaya Enter di isian email tidak ikut dihitung salah sandi.
  const kirim = async (e) => {
    e.preventDefault();
    const { username, password: sandi } = e.currentTarget.elements;
    const kosong = [username, sandi].find((x) => !x.value.trim());
    if (kosong) { kosong.focus(); return; }
    if (berjalan.current) return;
    berjalan.current = true; setSibuk(true);
    try { await onLogin(username.value, sandi.value); } finally { berjalan.current = false; setSibuk(false); }
  };
  const masukCepat = (mail) => { setEmail(mail); setPassword(contoh.DEMO_PASSWORD); onLogin(mail, contoh.DEMO_PASSWORD); };
  return (
    <main data-testid="login-screen" className="app-shell login-screen">
      <section className="login-card">
        <div className="login-left">
          <div className="login-brand-mark"><Layers3 size={20} /></div>
          <p className="mt-5 text-fs-12 font-semibold text-kn-action">Akses sesuai peran</p>
          <h1 data-testid="login-title" className="login-title">Kain Nusantara Control Center</h1>
          <p data-testid="login-subtitle" className="login-sub">Masuk sesuai peran Anda — Admin, Manajer, Admin Sales, Finance, Sales, atau Gudang — untuk akses menu dan aksi sesuai izin.</p>
          {contoh && (
            <div className="mt-5 grid grid-cols-2 gap-2">
              {contoh.AKUN_CONTOH.map(({ key, label, mail }) => (
                <button key={mail} type="button" data-testid={`demo-login-${key}-button`} className="secondary-button justify-start"
                  onClick={() => masukCepat(mail)}>
                  <ShieldCheck size={14} /> {label}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="login-right">
          <h2 className="login-form-title">Masuk</h2>
          <p data-testid="login-notice" className="login-form-sub">{notice || (contoh ? `Sandi contoh (semua akun): ${contoh.DEMO_PASSWORD}` : "Isi email dan sandi akun Anda.")}</p>
          <form className="grid gap-3" onSubmit={kirim} noValidate>
            <label className="grid gap-1">
              <span className="text-fs-12 font-semibold text-kn-neutral">Email</span>
              <input data-testid="login-email-input" className="field" name="username" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="email@perusahaan.id"
                inputMode="email" autoComplete="username" autoCapitalize="off" autoCorrect="off" spellCheck={false} />
            </label>
            <label className="grid gap-1">
              <span className="text-fs-12 font-semibold text-kn-neutral">Sandi</span>
              <input data-testid="login-password-input" className="field" name="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" autoComplete="current-password" />
            </label>
            <button type="submit" data-testid="login-submit-button" className="primary-button w-full" disabled={sibuk}><ShieldCheck size={16} /> Masuk</button>
          </form>
        </div>
      </section>
    </main>
  );
}
