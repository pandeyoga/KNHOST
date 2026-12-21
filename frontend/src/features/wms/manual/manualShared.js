/**
 * ADAPTASI P1c — potongan bersama layar Barang Masuk Manual (BMM) & Barang Keluar Manual (BKL): status dokumen,
 * kalimat galat aksi, ringkasan panjang, dan pemuat daftar berbatas server (`skip`/`limit` → `total`/`truncated`).
 * Bentuk API: `.superpowers/sdd/2026-12-20-mode-adaptasi-inventory/task-1-report.md` & `task-2-report.md`.
 */
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { formatQty } from "../../../utils/formatters";

/** Saringan status dokumen (dropdown, pola UI §1.2). Label = `doc_posting_claim.STATUS_LABEL` server. */
export const PILIHAN_STATUS = [
  { value: "", label: "Semua status" },
  { value: "draft", label: "Draf" },
  { value: "posting", label: "Sedang diposting" },
  { value: "posted", label: "Sudah diposting" },
  { value: "cancelled", label: "Dibatalkan" },
];

/** Lencana status dokumen (`StatusBadge`): posting yang terhenti (`posting_failed`) dibedakan dari yang berjalan. */
export function statusDokumen(doc) {
  const st = doc?.status || "";
  if (st === "posting" && doc?.posting_failed) return { label: "Posting terhenti", tone: "danger", icon: "alert" };
  if (st === "posting") return { label: doc?.status_label || "Sedang diposting", tone: "info", icon: "clock" };
  if (st === "posted") return { label: doc?.status_label || "Sudah diposting", tone: "success", icon: "check" };
  if (st === "cancelled") return { label: doc?.status_label || "Dibatalkan", tone: "neutral", icon: "ban" };
  return { label: doc?.status_label || "Draf", tone: "neutral", icon: "draft" };
}

/** Kalimat galat aksi dokumen. `POSTING_TERHENTI` (posting lanjutan yang tidak bisa diselesaikan sendiri — mis. baris
 *  BKL yang rollnya tidak lagi dipegang) = kalimat server + arahan ke admin gudang (arahan koordinator 21 Des). */
export function teksGalat(e, fallback) {
  const t = apiErrorText(e, fallback);
  const kode = e?.response?.data?.detail?.code;
  return kode === "POSTING_TERHENTI" ? `${t} Bila Posting lagi tetap gagal, hubungi admin gudang.` : t;
}

/** [{qty, unit}] → "157,5 yard" / "100 yard + 20 meter" (dijumlah per satuan, urutan kemunculan). */
export function ringkasPanjang(rows = []) {
  const per = new Map();
  rows.forEach(({ qty, unit }) => {
    const u = unit || "";
    per.set(u, (per.get(u) || 0) + (Number(qty) || 0));
  });
  return [...per.entries()].map(([u, n]) => `${formatQty(Math.round(n * 10000) / 10000)}${u ? ` ${u}` : ""}`).join(" + ");
}

//: Status roll yang masih dicetakkan label RFID — salinan `rfid_service.PHYSICAL_STATUSES` server (stok fisik
//: `roll_service.PHYSICAL_ROLL_STATUSES` + transit + `receiving`), aturan yang sama dengan `rfid_print_plan.document_candidates`.
export const STATUS_CETAK_RFID = new Set(["available", "reserved", "committed", "picked", "packed", "hold", "wip",
  "quarantine", "blocked", "damaged", "in_transit_sales", "in_transit_transfer", "receiving"]);

/** Roll BMM yang masih perlu label RFID menurut data rincian (tinjauan P1c 4): masih fisik, panjang > 0, belum ber-tag.
 *  Tag hidup tanpa bukti chip juga dicetak server — hitungan dialog cetak (pratinjau server) tetap kebenarannya. */
export const perluLabelRfid = (r) => STATUS_CETAK_RFID.has(r?.status) && Number(r?.length_remaining) > 0 && !r?.rfid_tag_id;

/** Isi pindaian → kode pencarian: spasi dibuang, huruf besar (nomor roll & EPC tersimpan berhuruf besar; pencarian
 *  server peka huruf — tinjauan P1c 8). */
export const kodePindai = (teks) => String(teks ?? "").trim().toUpperCase();

/** Kepala permintaan berkunci idempoten (awalan BMM/BKL ada di `IDEMPOTENT_PREFIXES` server). */
export const denganKunci = (k) => ({ headers: { "Idempotency-Key": k } });

const BATAS = 50;

/**
 * Daftar dokumen berbatas server: `{items, total, truncated, petunjuk}` + muat berikutnya. `kunci` (mis. PT aktif)
 * memaksa muat ulang. Pencarian ditunda 300 ms. Galat = objek (ditampilkan `ResponsiveTable` lewat `apiErrorText`).
 */
export function useDaftarDokumen(endpoint, { params = {}, search = "", kunci = "" } = {}) {
  const [data, setData] = useState({ items: [], total: 0, truncated: false, petunjuk: "" });
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [moreBusy, setMoreBusy] = useState(false);
  const [cari, setCari] = useState(search);
  const seq = useRef(0);
  const paramsKey = useMemo(() => JSON.stringify(params || {}), [params]);

  useEffect(() => {
    const t = setTimeout(() => setCari(search), 300);
    return () => clearTimeout(t);
  }, [search]);

  const minta = useCallback((skip) => axios.get(`${API}${endpoint}`, {
    params: { ...JSON.parse(paramsKey), ...(cari.trim() ? { q: cari.trim() } : {}), skip, limit: BATAS },
  }), [endpoint, paramsKey, cari]);

  const reload = useCallback(async () => {
    const my = ++seq.current;
    setLoading(true);
    try {
      const r = await minta(0);
      if (my !== seq.current) return;
      const d = r.data || {};
      setData({ items: d.items || [], total: Number(d.total) || 0, truncated: Boolean(d.truncated), petunjuk: d.petunjuk || "" });
      setError(null);
    } catch (e) {
      if (my !== seq.current) return;
      setError(e);
    } finally {
      if (my === seq.current) setLoading(false);
    }
  }, [minta]);

  useEffect(() => { reload(); }, [reload, kunci]);

  const loadMore = useCallback(async () => {
    setMoreBusy(true);
    try {
      const r = await minta(data.items.length);
      const d = r.data || {};
      setData((x) => {
        const ada = new Set(x.items.map((it) => it.id));
        const items = [...x.items, ...(d.items || []).filter((it) => !ada.has(it.id))];
        return { ...x, items, total: Number(d.total) || x.total, truncated: Number(d.total) > items.length };
      });
    } catch (e) {
      setError(e);
    } finally { setMoreBusy(false); }
  }, [minta, data.items.length]);

  return { ...data, loading, error, reload, loadMore, moreBusy };
}


/** Tinjauan akhir m6 — tutup formulir BMM/BKL (Esc, klik luar, ✕, Batal) dengan isian yang belum disimpan → tanya
 *  "Buang perubahan?" dulu. `isi` = keadaan formulir (dibandingkan dengan keadaan saat dibuka; kunci React `key`
 *  diabaikan). Tanpa perubahan → langsung tertutup. Hanya formulir yang memakainya — FormModal lain tidak berubah. */
export function useTutupAman(isi, onClose) {
  const teks = JSON.stringify(isi, (k, v) => (k === "key" ? undefined : v));
  const awal = useRef(null);
  if (awal.current === null) awal.current = teks;
  const berubah = teks !== awal.current;
  return useCallback(async () => {
    if (berubah && !(await askConfirm({
      title: "Buang perubahan?", message: "Isian formulir ini belum disimpan dan akan hilang bila ditutup.",
      confirmLabel: "Buang perubahan", cancelLabel: "Lanjut mengisi", tone: "danger", testId: "form-buang-konfirmasi",
    }))) return;
    onClose?.();
  }, [berubah, onClose]);
}
