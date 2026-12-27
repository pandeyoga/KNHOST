import { useState } from "react";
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
                <button key={mail} data-testid={`demo-login-${key}-button`} className="secondary-button justify-start"
                  onClick={() => masukCepat(mail)}>
                  <ShieldCheck size={14} /> {label}
                </button>
              ))}
            </div>
          )}
        </div>
        <div className="login-right">
          <h2 className="login-form-title">Masuk</h2>
          <p data-testid="login-notice" className="login-form-sub">{notice || (contoh ? `Password demo (semua akun): ${contoh.DEMO_PASSWORD}` : "Isi email dan sandi akun Anda.")}</p>
          <div className="grid gap-3">
            <label className="grid gap-1">
              <span className="text-fs-12 font-semibold text-kn-neutral">Email</span>
              <input data-testid="login-email-input" className="field" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="email@perusahaan.id" autoComplete="email" />
            </label>
            <label className="grid gap-1">
              <span className="text-fs-12 font-semibold text-kn-neutral">Password</span>
              <input data-testid="login-password-input" className="field" type="password" value={password} onChange={(e) => setPassword(e.target.value)} placeholder="••••••••" autoComplete="current-password" />
            </label>
            <button data-testid="login-submit-button" className="primary-button w-full" onClick={() => onLogin(email, password)}><ShieldCheck size={16} /> Masuk</button>
          </div>
        </div>
      </section>
    </main>
  );
}
