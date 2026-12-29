/**
 * AccountFormDrawer (FASE E-3 / E2.1–E2.2) — buat & ubah akun.
 *
 * Aturan yang DITAMPILKAN, bukan disembunyikan:
 *  · Kalau akun ditautkan ke karyawan HR, badan usaha utamanya HANYA-BACA dan
 *    diambil dari HR — supaya penggajian dan hak akses tidak pernah bertentangan.
 *  · Peran yang tidak lintas PT terkunci di PT-nya; penugasan tambahan harus disebut satu per
 *    satu (bukan “semua PT” diam-diam). PR-T6: "lintas PT" dibaca dari nilai peran di server
 *    (`GET /api/roles` → `cross_entity`), bukan daftar tertulis Admin/Manajer.
 *  · Mengubah peran/penugasan MENCABUT sesi — dikatakan sebelum disimpan supaya
 *    admin tidak bingung kenapa orangnya tiba-tiba diminta masuk lagi.
 */
import { useEffect, useMemo, useRef, useState } from "react";
import { Save, UserCog, Info, Link2, Star } from "lucide-react";

import Button from "../../../components/Button";
import ErrorNotice from "../../../components/ErrorNotice";
import FormModal from "../../../components/FormModal";
import KNSelect from "../../../components/KNSelect";
import SearchInput from "../../../components/SearchInput";
import { AccountLocationScope } from "./AccountLocationScope";
import AccountRoleSummary from "./AccountRoleSummary";
import useAturanSandi from "../../../hooks/useAturanSandi";
import useDomainEnums from "../../../hooks/useDomainEnums";
import { entityFull } from "../../../utils/entityLabel";
import { askConfirm } from "../../../services/confirmService";
import { createUser, patchUser, availableEmployees, ROLE_OPTIONS, publicRoles,
  errText, manageableRoles } from "./entityApi";


// AG-T5 — tiga pilihan golongan kartu tindakan asisten pada sakelar "Asisten Keuangan" (urutan tampil).
const AI_LEVELS = [["", "Baca saja"], ["B", "Uang masuk"], ["C", "Uang masuk, uang keluar, dan jurnal"]];
const AI_LEVEL_CLASSES = { "": [], B: ["B"], C: ["B", "C"] };

export default function AccountFormDrawer({ user, entities = [], selectedEntity,
  onClose, onSaved, onError, canViewRoles = false, canConfigureAi = false }) {
  const editing = Boolean(user?.id);
  const minimalSandi = useAturanSandi();
  const [form, setForm] = useState(() => ({
    name: user?.name || "",
    email: user?.email || "",
    phone: user?.phone || "",
    role: user?.role || "",   // PR-T6 — tanpa pilihan awal pada akun baru (dulu Sales); wajib dipilih
    password: "",
    employee_id: user?.employee_id || "",
    home_entity_id: user?.home_entity_id
      || (selectedEntity && selectedEntity !== "all" ? selectedEntity : (entities[0]?.id || "")),
    allowed_entity_ids: user?.allowed_entity_ids || [],
    // FASE L — lini produk yang boleh dikerjakan. KOSONG = SEMUA LINI (bawaan).
    allowed_line_codes: user?.allowed_line_codes || [],
    location_site_ids: user?.location_site_ids || [],
    location_warehouse_ids: user?.location_warehouse_ids || [],
  }));
  // AG-T2 (K-45) — sakelar Asisten Keuangan per akun; hanya pemegang `ai.configure` yang bisa mengubahnya.
  const savedAiFinance = Boolean(user?.ai_finance?.enabled);
  const [aiFinance, setAiFinance] = useState(savedAiFinance);
  // AG-T3 / AG-T5 — golongan kartu tindakan per akun: "Baca saja" ([]) · "Uang masuk" (["B"]: kwitansi, pencocokan bank,
  // alokasi titipan, ulang jurnal gagal) · "Uang masuk, uang keluar, dan jurnal" (["B","C"]). Tetap butuh izin & sakelar
  // PT; diubah pemegang `ai.configure`.
  const savedClasses = user?.ai_finance?.classes || [];
  const savedLevel = savedClasses.includes("C") ? "C" : savedClasses.includes("B") ? "B" : "";
  const [aiLevel, setAiLevel] = useState(savedLevel);
  const awal = useRef(null);
  if (awal.current === null) awal.current = JSON.stringify([form, savedAiFinance, savedLevel]);
  const berubah = JSON.stringify([form, aiFinance, aiLevel]) !== awal.current;
  const [empQuery, setEmpQuery] = useState("");
  const [employees, setEmployees] = useState([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // UAT 24 Okt (audit UI tahap 2, G5-24) — kotak merah "Nama wajib diisi / Email wajib diisi" dulu sudah tampil saat
  // form baru dibuka. Kini galat muncul setelah pengguna mencoba menyimpan.
  const [tried, setTried] = useState(false);

  const set = (patch) => setForm((f) => ({ ...f, ...patch }));
  // PR-T6 — daftar peran server: lintas PT (`cross_entity`) dan peran dasar peran kustom untuk label pilihan.
  const [serverRoles, setServerRoles] = useState(null);
  useEffect(() => {
    let alive = true;
    Promise.resolve().then(() => publicRoles()).then((r) => { if (alive) setServerRoles(r || []); })
      .catch(() => { if (alive) setServerRoles([]); });
    return () => { alive = false; };
  }, []);
  const roleRow = (serverRoles || []).find((r) => r.id === form.role);
  const isCross = Boolean(roleRow?.cross_entity);
  // PR-T1 — pilihan peran hanya yang boleh dikelola pelaku (null = semua). Peran akun yang sedang diubah tetap
  // tampil supaya isian tidak kosong.
  const [allowedRoles, setAllowedRoles] = useState(null);
  useEffect(() => {
    let alive = true;
    manageableRoles()
      .then((r) => { if (alive) setAllowedRoles(r.all ? null : new Set(r.roles || [])); })
      .catch(() => { if (alive) setAllowedRoles(null); });
    return () => { alive = false; };
  }, []);
  const baseName = (id) => (serverRoles || []).find((r) => r.id === id)?.label || "peran tidak dikenal";
  const roleOptions = ((serverRoles && serverRoles.length)
    ? serverRoles.map((r) => ({ value: r.id, label: r.custom && r.base_role ? `${r.label} · peran dasar ${baseName(r.base_role)}` : r.label }))
    : ROLE_OPTIONS.map((r) => ({ value: r.value, label: r.label })))
    .filter((r) => !allowedRoles || allowedRoles.has(r.value) || (editing && r.value === user?.role));
  useEffect(() => {
    if (!editing && allowedRoles && form.role && !allowedRoles.has(form.role)) set({ role: "" });
  }, [allowedRoles]);   // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    let alive = true;
    availableEmployees({ q: empQuery, entity_id: "" })
      .then((rows) => { if (alive) setEmployees(rows); })
      .catch(() => { if (alive) setEmployees([]); });
    return () => { alive = false; };
  }, [empQuery]);

  const linkedEmployee = useMemo(
    () => employees.find((e) => e.id === form.employee_id) || user?.employee || null,
    [employees, form.employee_id, user]
  );
  const homeFromHr = Boolean(form.employee_id && linkedEmployee?.entity_id);
  const effectiveHome = homeFromHr ? linkedEmployee.entity_id : form.home_entity_id;

  const willRevoke = editing && (
    form.role !== user.role
    || effectiveHome !== user.home_entity_id
    || JSON.stringify([...(form.allowed_entity_ids || [])].sort())
       !== JSON.stringify([...(user.allowed_entity_ids || [])].sort())
    // FASE L — mengubah hak lini juga mencabut sesi (hak baca berubah).
    || JSON.stringify([...(form.allowed_line_codes || [])].sort())
       !== JSON.stringify([...(user.allowed_line_codes || [])].sort())
    || Boolean(form.password)
  );

  const errors = useMemo(() => {
    const out = [];
    if (!form.name.trim()) out.push("Nama wajib diisi.");
    if (!form.email.trim()) out.push("Email wajib diisi (dipakai untuk masuk).");
    if (!form.role) out.push("Peran wajib dipilih.");
    if (!editing && !form.password) out.push("Sandi awal wajib diisi.");
    if (form.password && form.password.length < minimalSandi) {
      out.push(`Sandi minimal ${minimalSandi} karakter.`);
    }
    if (!effectiveHome) out.push("PT utama wajib dipilih.");
    return out;
  }, [form, editing, effectiveHome, minimalSandi]);

  // PR-T6 — melepas / mengganti tautan karyawan yang sudah tersimpan meminta konfirmasi.
  const chooseEmployee = async (id) => {
    const saved = editing ? (user?.employee_id || "") : "";
    if (saved && form.employee_id === saved && id !== saved) {
      const name = linkedEmployee?.name || user?.employee?.name || "karyawan ini";
      const ok = await askConfirm({ title: `Lepas tautan ke ${name}?`,
        message: "Data karyawan lama tidak lagi menunjuk akun ini setelah disimpan.", confirmLabel: "Ya, lepas" });
      if (!ok) return;
    }
    set({ employee_id: id });
  };

  const toggleAllowed = (id) => {
    setForm((f) => {
      const cur = new Set(f.allowed_entity_ids || []);
      if (cur.has(id)) cur.delete(id); else cur.add(id);
      return { ...f, allowed_entity_ids: Array.from(cur) };
    });
  };

  // FASE L — pilihan lini datang dari MASTER (`/api/enums` → product_line), bukan
  // daftar hardcode: lini keempat yang ditambah pemilik langsung bisa diberikan
  // ke akun tanpa perubahan kode.
  const { options } = useDomainEnums();
  const lineOptions = useMemo(() => options("product_line"), [options]);

  const toggleLine = (code) => {
    setForm((f) => {
      const cur = new Set(f.allowed_line_codes || []);
      if (cur.has(code)) cur.delete(code); else cur.add(code);
      return { ...f, allowed_line_codes: Array.from(cur) };
    });
  };

  const submit = async () => {
    if (errors.length) { setTried(true); return; }
    setBusy(true);
    setError("");
    try {
      if (editing) {
        const data = {
          name: form.name, email: form.email, phone: form.phone, role: form.role,
          employee_id: form.employee_id,
          ...(homeFromHr ? {} : { home_entity_id: form.home_entity_id }),
          ...(isCross ? {} : { allowed_entity_ids: form.allowed_entity_ids }),
          allowed_line_codes: form.allowed_line_codes || [],   // FASE L
          location_site_ids: form.location_site_ids || [], location_warehouse_ids: form.location_warehouse_ids || [],
          ...(form.password ? { password: form.password } : {}),
          ...(canConfigureAi && (aiFinance !== savedAiFinance || aiLevel !== savedLevel) ? { ai_finance: {
            ...(aiFinance !== savedAiFinance ? { enabled: aiFinance } : {}),
            ...(aiLevel !== savedLevel ? { classes: AI_LEVEL_CLASSES[aiLevel] } : {}) } } : {}),
        };
        const res = await patchUser(user.id, data);
        onSaved?.(
          `Akun ${res.name} diperbarui.`
          + (res.sessions_revoked
            ? ` ${res.sessions_revoked} sesi dicabut (${(res.revoke_reasons || []).join(", ")}) —`
              + " dia perlu masuk lagi."
            : "")
        );
      } else {
        const res = await createUser({
          name: form.name, email: form.email, phone: form.phone, role: form.role,
          password: form.password,
          employee_id: form.employee_id,
          home_entity_id: form.home_entity_id,
          allowed_entity_ids: form.allowed_entity_ids,
          allowed_line_codes: form.allowed_line_codes || [],   // FASE L
          location_site_ids: form.location_site_ids || [], location_warehouse_ids: form.location_warehouse_ids || [],
        });
        onSaved?.(
          // INV-UI-02 — nama badan usaha lewat helper bersama; id teknis (`ent_ksc`)
          // TIDAK BOLEH muncul ke pengguna walau sebagai cadangan.
          `Akun ${res.name} dibuat di ${entityFull(res.home_entity)}.`
          + (res.home_from_hr ? " PT utamanya diambil dari data karyawan (HR)." : "")
        );
      }
    } catch (e) {
      setError(errText(e, "Gagal menyimpan akun."));
      onError?.(errText(e, "Gagal menyimpan akun."));
    } finally {
      setBusy(false);
    }
  };

  return (
    // G7-L6 — jendela form baku: layar penuh di HP, Esc menutup, isian yang belum disimpan ditanya dulu.
    <FormModal open onClose={onClose} testId="account-form" icon={UserCog} busy={busy} dirty={berubah}
      title={editing ? `Ubah akun ${user.name}` : "Tambah akun"} subtitle="Akun menentukan data PT mana yang boleh dilihat orang ini."
      footer={({ tutup }) => (
        <div className="kn-modal-actions">
          <Button testId="account-form-cancel" onClick={tutup} disabled={busy}>Batal</Button>
          <Button jenis="utama" icon={Save} sibuk={busy} testId="account-form-submit" onClick={submit}>
            {editing ? "Simpan perubahan" : "Simpan akun"}</Button>
        </div>
      )}>
        <div className="grid gap-3" data-testid="account-form-drawer">
          <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
            <div className="grid gap-1">
              <label className="form-label">Nama <span className="text-kn-danger-text">*</span></label>
              <input className="field" data-testid="account-form-name"
                     value={form.name} onChange={(e) => set({ name: e.target.value })} />
            </div>
            <div className="grid gap-1">
              <label className="form-label">Email untuk masuk <span className="text-kn-danger-text">*</span></label>
              <input className="field" data-testid="account-form-email"
                     value={form.email} onChange={(e) => set({ email: e.target.value })} />
            </div>
            <div className="grid gap-1">
              <label className="form-label">Telepon / WhatsApp (opsional)</label>
              <input className="field" data-testid="account-form-phone"
                     value={form.phone} onChange={(e) => set({ phone: e.target.value })} />
            </div>
            <div className="grid gap-1">
              <label className="form-label">{editing ? "Sandi baru (opsional)" : <>Sandi awal <span className="text-kn-danger-text">*</span></>}</label>
              <input className="field" type="password" data-testid="account-form-password"
                     placeholder={editing ? "biarkan kosong = tidak diubah" : `minimal ${minimalSandi} karakter`}
                     value={form.password}
                     onChange={(e) => set({ password: e.target.value })} />
            </div>
          </div>

          <div className="grid gap-1">
            <label className="form-label">Peran <span className="text-kn-danger-text">*</span></label>
            <KNSelect className="field" data-testid="account-form-role" placeholder="Pilih peran…"
                      value={form.role} onValueChange={(v) => set({ role: v })} options={roleOptions} />
            {allowedRoles && (
              <p className="text-fs-13 text-kn-neutral" data-testid="account-form-role-limited">
                Hanya peran yang boleh Anda kelola yang ditampilkan.
              </p>
            )}
            {form.role && (
              <p className="text-fs-13 text-kn-text-2" data-testid="account-form-cross">
                {isCross ? "Peran ini membuka semua PT aktif." : "Peran ini hanya membuka PT yang dicentang di bawah."}
              </p>
            )}
            <AccountRoleSummary roleId={form.role} canViewRoles={canViewRoles} />
          </div>

          {/* E2.1 — taut karyawan HR */}
          <div className="rounded-md border border-kn-divider p-3"
               data-testid="account-form-hr">
            <div className="mb-1.5 flex items-center gap-1.5">
              <Link2 size={13} className="text-kn-action" />
              <p className="form-label">Tautkan ke karyawan (HR)</p>
            </div>
            <div className="mb-1.5">
              <SearchInput value={empQuery} onChange={setEmpQuery} placeholder="Cari nama karyawan" testId="account-form-hr-search" />
            </div>
            <div className="max-h-48 overflow-auto">
              <button type="button" data-testid="account-form-hr-none"
                      onClick={() => chooseEmployee("")}
                      className={`mb-1 w-full min-h-[40px] rounded-md border px-2.5 py-1 text-left text-fs-13 ${
                        !form.employee_id ? "border-kn-action bg-kn-action-soft font-semibold"
                          : "border-kn-field-border bg-white"}`}>
                Tidak ditautkan (PT diisi sendiri)
              </button>
              {form.employee_id && linkedEmployee && !employees.some((e) => e.id === form.employee_id) && (
                <button type="button" data-testid="account-form-hr-linked"
                        className="mb-1 w-full rounded-md border border-kn-action bg-kn-action-soft px-2 py-1 text-left text-fs-13 font-semibold">
                  {[linkedEmployee.code, linkedEmployee.name].filter(Boolean).join(" · ")}
                  <span className="ml-1 text-fs-13 font-normal text-kn-text-2">(tertaut ke akun ini)</span>
                </button>
              )}
              {employees.map((e) => (
                <button key={e.id} type="button" data-testid={`account-form-hr-${e.id}`}
                        onClick={() => chooseEmployee(e.id)}
                        className={`mb-1 w-full min-h-[40px] rounded-md border px-2.5 py-1 text-left text-fs-13 ${
                          form.employee_id === e.id
                            ? "border-kn-action bg-kn-action-soft font-semibold"
                            : "border-kn-field-border bg-white"}`}>
                  {e.code} · {e.name}
                  <span className="ml-1 text-fs-13 text-kn-text-2">({e.entity_name})</span>
                </button>
              ))}
              {employees.length === 0 && (
                <p className="text-fs-13 text-kn-neutral" data-testid="account-form-hr-empty">
                  Tidak ada karyawan tanpa akun yang cocok. Tambahkan karyawan lewat menu SDM
                  bila perlu.
                </p>
              )}
            </div>
            {!form.employee_id && (
              <p className="mt-1 flex items-start gap-1 text-fs-13 text-kn-warning-text">
                <Info size={11} className="mt-0.5 shrink-0" />
                Tanpa tautan, PT akun bisa berbeda dari data penggajian. Tautkan bila orangnya memang karyawan.
              </p>
            )}
          </div>

          {/* Badan usaha utama */}
          <div className="grid gap-1" data-testid="account-form-home">
            <label className="form-label">PT utama <span className="text-kn-danger-text">*</span></label>
            {homeFromHr ? (
              <div className="flex items-center gap-2 rounded-md border border-kn-success-text bg-kn-success-soft px-2.5 py-1.5"
                   data-testid="account-form-home-locked">
                <Star size={12} className="text-kn-success-text" />
                <span className="text-fs-13 font-semibold text-kn-text">
                  {entities.find((x) => x.id === effectiveHome)?.legal_name || effectiveHome}
                </span>
                <span className="ml-auto text-fs-13 text-kn-success-text">
                  diisi dari data karyawan, tidak bisa diubah di sini
                </span>
              </div>
            ) : (
              <KNSelect className="field" data-testid="account-form-home-select"
                        value={form.home_entity_id}
                        onValueChange={(v) => set({
                          home_entity_id: v,
                          allowed_entity_ids: Array.from(
                            new Set([...(form.allowed_entity_ids || []), v])) })}
                        options={entities.map((e) => ({
                          value: e.id, label: e.legal_name || e.short_name }))}
                        placeholder="Pilih PT" />
            )}
          </div>

          {/* Penugasan tambahan (hanya untuk peran non-lintas) */}
          {!isCross && (
            <div className="rounded-md border border-kn-divider p-3"
                 data-testid="account-form-allowed">
              <p className="form-label mb-1">PT tambahan yang boleh diakses</p>
              <div className="flex flex-wrap gap-1.5">
                {entities.map((e) => {
                  const isHome = e.id === effectiveHome;
                  const on = isHome || (form.allowed_entity_ids || []).includes(e.id);
                  return (
                    <button key={e.id} type="button"
                            data-testid={`account-form-allowed-${e.id}`}
                            disabled={isHome}
                            onClick={() => toggleAllowed(e.id)}
                            className={`min-h-[36px] rounded-md border px-3 py-1 text-fs-13 font-semibold disabled:opacity-70 ${
                              on ? "border-kn-action bg-kn-action-soft text-kn-action"
                                 : "border-kn-field-border bg-white text-kn-text-2"}`}>
                      {isHome && <Star size={9} className="mr-1 inline" />}
                      {e.short_name || e.legal_name}
                    </button>
                  );
                })}
              </div>
              <p className="mt-1 text-fs-13 text-kn-neutral">
                PT utama (★) selalu termasuk. Yang tidak dipilih tidak terlihat oleh orang ini, termasuk pesanan, pelanggan, stok,
                dan laporannya.
              </p>
            </div>
          )}

          {/* FASE L — LINI PRODUK yang boleh dikerjakan. Ditaruh SESUDAH penugasan
              badan usaha karena urutannya memang begitu di kepala admin: "orang ini
              di PT mana" → "mengerjakan lini apa". Kosong = SEMUA lini (bawaan). */}
          <div className="rounded-md border border-kn-divider p-3"
               data-testid="account-form-lines">
            <p className="form-label mb-1">Lini produk yang boleh diakses</p>
            {lineOptions.length === 0 ? (
              <p className="text-fs-13 text-kn-neutral" data-testid="account-form-lines-empty">
                Belum ada lini produk. Tambahkan di Pengaturan › Perusahaan (PT) › Master per PT.
              </p>
            ) : (
              <div className="flex flex-wrap gap-1.5">
                <button type="button" data-testid="account-form-line-all"
                        onClick={() => set({ allowed_line_codes: [] })}
                        className={`min-h-[36px] rounded-md border px-3 py-1 text-fs-13 font-semibold ${
                          (form.allowed_line_codes || []).length === 0
                            ? "border-kn-action bg-kn-action-soft text-kn-action"
                            : "border-kn-field-border bg-white text-kn-text-2"}`}>
                  Semua lini
                </button>
                {lineOptions.map((o) => {
                  const on = (form.allowed_line_codes || []).includes(o.value);
                  return (
                    <button key={o.value} type="button"
                            data-testid={`account-form-line-${o.value}`}
                            onClick={() => toggleLine(o.value)}
                            className={`min-h-[36px] rounded-md border px-3 py-1 text-fs-13 font-semibold ${
                              on ? "border-kn-special-text bg-kn-special-soft text-kn-special-text"
                                 : "border-kn-field-border bg-white text-kn-text-2"}`}>
                      {o.label}
                    </button>
                  );
                })}
              </div>
            )}
            <p className="mt-1 text-fs-13 text-kn-neutral">
              Bila sebuah lini dipilih, orang ini hanya melihat dan mengerjakan produk, pesanan, dan roll lini itu. Data lama yang belum
              punya lini tetap terlihat.
            </p>
          </div>

          {editing && (
            // Cek layar 14 Nov — gaya blok sama dengan tetangganya (judul `kicker`, latar abu), tanpa hex baru.
            <div className="form-subsection" data-testid="account-form-ai-finance">
              <p className="form-label mb-1">Asisten keuangan (Tanya KN)</p>
              <label className="flex items-center gap-2">
                <input type="checkbox" role="switch" className="h-4 w-4" data-testid="account-form-ai-finance-switch"
                       checked={aiFinance} disabled={!canConfigureAi}
                       onChange={(e) => setAiFinance(e.target.checked)} />
                <span className="text-fs-13 font-semibold text-kn-text">Boleh bertanya soal keuangan</span>
                <span className="text-fs-13 text-kn-text-2" data-testid="account-form-ai-finance-state">
                  {aiFinance ? "Menyala" : "Mati"}
                </span>
              </label>
              <p className="mt-1 text-fs-13 text-kn-text-2">
                Mati = akun ini tidak bisa bertanya soal keuangan lewat Tanya KN.
              </p>
              <fieldset className="mt-2" data-testid="account-form-ai-level" disabled={!canConfigureAi}>
                <legend className="text-fs-13 font-semibold text-kn-text">Kartu tindakan yang boleh disetujui</legend>
                <div className="mt-1 flex flex-col gap-1">
                  {AI_LEVELS.map(([value, label]) => (
                    <label key={value || "baca"} className="flex items-center gap-2 text-fs-13 text-kn-text">
                      <input type="radio" name="account-form-ai-level" className="h-4 w-4" value={value}
                             checked={aiLevel === value} onChange={() => setAiLevel(value)}
                             data-testid={`account-form-ai-level-${value || "baca"}`} />
                      {label}
                    </label>
                  ))}
                </div>
              </fieldset>
              <p className="mt-1 text-fs-13 text-kn-text-2" data-testid="account-form-ai-level-help">
                Uang masuk: kwitansi, pencocokan bank, alokasi titipan, dan ulang jurnal yang disiapkan asisten (butuh akses
                &apos;Siapkan dan setujui tindakan&apos;). Uang keluar dan jurnal: bayar tagihan pemasok, bayar kontrabon,
                dan kas manual (butuh akses &apos;Tindakan uang keluar&apos;), jurnal manual dan balik jurnal (butuh akses
                &apos;Tindakan jurnal&apos;). Keduanya juga butuh pengaturan PT yang menyala.
              </p>
              {!canConfigureAi && (
                <p className="mt-1 text-fs-13 text-kn-text-2" data-testid="account-form-ai-finance-readonly">
                  Hanya-baca: yang bisa menyalakan adalah pemegang akses pengaturan asisten (Asisten Tanya KN).
                </p>
              )}
            </div>
          )}

          <AccountLocationScope role={form.role} siteIds={form.location_site_ids || []}
                                warehouseIds={form.location_warehouse_ids || []} onChange={set} />

          {willRevoke && (
            <div className="flex items-start gap-1.5 rounded-md border border-kn-warning-text bg-kn-warning-soft p-2.5"
                 data-testid="account-form-revoke-warning">
              <Info size={13} className="mt-0.5 shrink-0 text-kn-warning-text" />
              <p className="text-fs-13 text-kn-text">
                Sesudah disimpan, {user?.name} otomatis keluar dari semua perangkat dan harus masuk lagi supaya hak akses barunya berlaku.
              </p>
            </div>
          )}

          {tried && errors.length > 0 && (
            <ul className="space-y-1 rounded-md border border-kn-danger-text bg-kn-danger-soft p-2.5"
                data-testid="account-form-errors">
              {errors.map((e, i) => (
                <li key={i} className="text-fs-13 text-kn-danger-text">• {e}</li>
              ))}
            </ul>
          )}
          <ErrorNotice message={error} testId="account-form-error" />
        </div>
    </FormModal>
  );
}
