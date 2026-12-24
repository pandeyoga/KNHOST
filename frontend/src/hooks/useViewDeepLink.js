/**
 * useViewDeepLink — deep-link UNIVERSAL `?view=<viewId>[&tab=<tab>][&entity=<entityId>]`.
 *
 * KENAPA ADA (FASE E-4):
 * SPA ini sengaja dibangun tanpa react-router: seluruh navigasi lewat state `activeView`
 * di `App.js`. Konsekuensinya SATU layar tidak punya alamat — pengguna tidak bisa
 * mem-bookmark "Pricelist per-PT", tidak bisa mengirim tautan ke rekan ("buka layar ini"),
 * menyegarkan halaman selalu melempar balik ke halaman depan peran, dan alat uji otomatis
 * tidak punya jalan masuk selain menebak-nebak klik menu. Iterasi uji 213 gagal 70% justru
 * karena hal terakhir ini.
 *
 * Yang dilakukan hook ini — SATU arah baca, SATU arah tulis:
 *   1. BACA (sekali, setelah pengguna masuk): `?view=md-warehouses` → pindah ke layar itu.
 *      Nilai divalidasi terhadap menu peran (`resolveDeepLinkTarget`) sehingga tautan
 *      ke layar yang tidak boleh dilihat peran ini diabaikan begitu saja — bukan pintu
 *      belakang RBAC (server tetap penjaga terakhir).
 *   2. TULIS: setiap kali layar aktif berganti, alamat disegarkan dengan `replaceState`
 *      supaya bilah alamat selalu mencerminkan layar yang dilihat (bisa dibagikan).
 *      `replaceState` DIPILIH sadar: `pushState` akan menumpuk riwayat sehingga tombol
 *      "kembali" pada peramban terasa rusak (harus ditekan 10× untuk keluar).
 *
 * CATATAN: hook deep-link khusus yang sudah ada (`useConfigDeepLink`, `useTraceDeepLink`,
 * `useRndDeepLink`, `useCaseDeepLink`) tidak diganggu — parameter lain di query string
 * dipertahankan apa adanya.
 */
import { useEffect, useRef, useState } from "react";
import { resolveDeepLinkTarget } from "../config/navigationConfig";
import axios, { API } from "../services/apiClient";
import { docLinkTarget } from "../features/sales_admin/workDeskApi";
import { openLogistics } from "../features/logistics/logisticsDeepLink";
import { toast } from "@/hooks/use-toast";

const ENTITY_ID_RE = /^[A-Za-z0-9_-]{1,64}$/;

export default function useViewDeepLink({ role, ready, activeView, activeEntity, onNavigate, onPickEntity, onOpenDoc }) {
  const docRef = useRef(onOpenDoc);
  docRef.current = onOpenDoc;
  const consumed = useRef(false);
  const navRef = useRef(onNavigate);
  const entRef = useRef(onPickEntity);
  navRef.current = onNavigate;
  entRef.current = onPickEntity;

  // ─── 1) BACA alamat sekali saat sesi siap ──────────────────────────────────
  useEffect(() => {
    if (!ready || consumed.current) return;
    consumed.current = true;
    let params;
    try {
      params = new URLSearchParams(window.location.search);
    } catch (_) {
      return;
    }
    // Badan usaha aktif boleh ikut ditautkan (mis. tautan "lihat Pricelist Kanda").
    const ent = params.get("entity");
    if (ent && ENTITY_ID_RE.test(ent)) entRef.current?.(ent);

    // Alamat dokumen: ?doc=SO-0007 → cari nomornya → buka layar tujuan tersaring + detail terbuka.
    const docNo = params.get("doc");
    if (docNo && /^[A-Za-z0-9/_.-]{2,64}$/.test(docNo)) {
      axios.get(`${API}/documents/resolve`, { params: { number: docNo } })
        .then((r) => {
          const d = r.data || {};
          if (d.entity_id && d.entity_id !== "all") entRef.current?.(d.entity_id);
          const link = docLinkTarget(d);
          if (!link) {
            toast({ title: `Layar untuk ${d.number} belum tersedia`, description: `Jenis dokumen: ${d.ref_type}.` });
            return;
          }
          if (link.logistics) openLogistics(link.logistics);
          docRef.current?.(link);
        })
        .catch((e) => {
          toast({ title: `Dokumen ${docNo} tidak ditemukan`, variant: "destructive",
                  description: e?.response?.data?.detail || "Periksa nomornya atau cakupan badan usaha Anda." });
        })
        .finally(() => {
          try {
            const url = new URL(window.location.href);
            url.searchParams.delete("doc");
            window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
          } catch (_) { /* noop */ }
        });
      return;
    }
    const wanted = params.get("view");
    if (!wanted) return;
    const target = resolveDeepLinkTarget(wanted, role);
    if (!target) return;
    // Fase 3 · P1 — id lama yang kini alias mendarat di layar utama BESERTA presetnya (tab/mode/saringan).
    navRef.current?.(target.navId, target.view, params.get("tab") || target.tab,
      target.preset ? { preset: target.preset } : undefined);
  }, [ready, role]);

  // ─── 2) TULIS alamat agar layar aktif selalu bisa dibagikan ────────────────
  // Des 2026 — `kn-alamat-segarkan` = tombol Kembali HP baru mengembalikan alamat lama; ditulis ulang sesuai layarnya.
  // Catatan riwayat (`history.state`) dipertahankan: dipakai langkah Kembali (`utils/riwayatKembali.js`).
  const [segar, setSegar] = useState(0);
  useEffect(() => {
    const tulis = () => setSegar((n) => n + 1);
    window.addEventListener("kn-alamat-segarkan", tulis);
    return () => window.removeEventListener("kn-alamat-segarkan", tulis);
  }, []);
  useEffect(() => {
    if (!ready || !activeView) return;
    try {
      const url = new URL(window.location.href);
      // Halaman verifikasi dokumen publik punya path sendiri — jangan disentuh.
      if (url.pathname.startsWith("/verify-document/")) return;
      if (url.searchParams.get("view") === activeView
          && (!activeEntity || url.searchParams.get("entity") === activeEntity)) return;
      url.searchParams.set("view", activeView);
      // P18 AUTH-06 — badan usaha aktif ikut di alamat: tautan yang dibagikan/di-refresh tetap ter-scope.
      if (activeEntity && activeEntity !== "all" && ENTITY_ID_RE.test(activeEntity)) url.searchParams.set("entity", activeEntity);
      window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
    } catch (_) {
      /* peramban tanpa History API — abaikan, navigasi tetap jalan */
    }
  }, [ready, activeView, activeEntity, segar]);
}
