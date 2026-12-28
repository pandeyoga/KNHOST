/**
 * Akun contoh untuk tombol masuk cepat di lingkungan pengembangan dan uji.
 *
 * Berkas ini hanya dimuat `components/LoginScreen.jsx` bila `REACT_APP_KN_DEMO_DATA=true` saat layar dibangun; selain itu isinya
 * tidak ikut ke berkas hasil build. Jangan mengimpornya dari tempat lain (`scripts/guardrails/verify_akun_contoh.py`).
 * F-01 (uji pra-UAT 2026-10-21): satu sandi untuk semua akun seed, sama dengan `backend/scripts/demo_api.py` DEMO_PASSWORD.
 */
export const DEMO_PASSWORD = "demo12345";

// `key` dipakai untuk data-testid (stabil, jangan diterjemahkan); `label` yang dilihat pengguna.
export const AKUN_CONTOH = [
  { key: "admin", label: "Admin", mail: "admin@kainnusantara.id" },
  { key: "manager", label: "Manajer", mail: "manager@kainnusantara.id" },
  { key: "sales-admin", label: "Admin Sales", mail: "salesadmin@kainnusantara.id" },
  { key: "finance", label: "Finance", mail: "finance@kainnusantara.id" },
  { key: "sales", label: "Sales", mail: "sales@kainnusantara.id" },
  { key: "warehouse", label: "Gudang", mail: "warehouse@kainnusantara.id" },
];
