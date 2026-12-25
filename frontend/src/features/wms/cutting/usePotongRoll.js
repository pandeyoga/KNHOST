/**
 * usePotongRoll (WM-02) — data dan langkah potong roll untuk pesanan: reservasi panjang di roll induk yang belum dipotong
 * (`items`), roll anak yang identitasnya belum dicek (`kids`), konfirmasi potong, dan cek label. Dipakai layar Cutting dan
 * tab Potong di Lokasi Rak, supaya keduanya memakai satu jalan.
 */
import { useEffect, useState } from "react";
import axios, { API } from "../../../services/apiClient";
import { askConfirm } from "../../../services/confirmService";
import { apiErrorText } from "../../../utils/apiError";
import { parseDecimal } from "../../../utils/decimalInput";
import { notifySuccess } from "../../../utils/feedback";
import { formatQty } from "../../../utils/formatters";
import { LIVE_HEAVY_MIN_MS } from "../../../hooks/useLive";
import { RFID_TOPICS, useRfidLive } from "../../rfid/useRfidLive";   // DS-T17 — data seketika

// UAT 24 Okt — desimal koma diterima; isian kosong = pakai angka reservasi.
const num = (v) => { const n = parseDecimal(String(v ?? "")); return Number.isNaN(n) ? null : n; };
/** Sumber dokumen label RFID roll anak = roll induknya (Review M-10). */
export const sumberPotong = (k) => (k.parent_roll_id ? `cut:${k.parent_roll_id}` : "");

export default function usePotongRoll(whId = "") {
  const [semuaItems, setItems] = useState([]);
  const [semuaKids, setKids] = useState([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loaded, setLoaded] = useState(false);
  const [lastChild, setLastChild] = useState(null);   // roll anak terakhir → tawaran cetak label
  const [lastJobs, setLastJobs] = useState({ bySource: {}, byRoll: {} });

  // `{quiet}` (sinyal `rfid`/`inventory`): tanpa pesan galat; daftar lama tetap bila muat ulang diam gagal.
  const load = async (opts) => {
    try {
      const r = await axios.get(`${API}/inventory/pending-cuts`);
      setItems(r.data.items || []);
      setError("");
    } catch (e) { if (!(opts && opts.quiet === true)) setError(apiErrorText(e, "Antrean potong gagal dimuat.")); } finally { setLoaded(true); }
  };
  const loadKids = async () => {
    try { setKids((await axios.get(`${API}/inventory/cut-children-unverified`)).data.items || []); } catch (_) { /* galat sudah tampil dari daftar utama */ }
  };
  const muat = (o) => Promise.all([load(o), loadKids()]);
  useEffect(() => { muat(); }, [whId]); // eslint-disable-line react-hooks/exhaustive-deps
  // Ulasan akhir I1 — `pending-cuts` memindai semua gudang (pemuat berat): jarak minimum 5 dtk.
  useRfidLive(RFID_TOPICS.pendingCuts, muat, { minIntervalMs: LIVE_HEAVY_MIN_MS });

  const items = semuaItems.filter((i) => !whId || i.warehouse_id === whId);
  const kids = semuaKids.filter((i) => !whId || i.warehouse_id === whId);

  // Pekerjaan cetak RFID terakhir untuk SEMUA tombol layar ini dimuat dalam satu permintaan `source_in`: per sumber (tombol
  // "semua") dan per roll anak (Review ulang N-5 — pekerjaan yang memuat roll itu, bukan milik saudara satu induk).
  const srcKey = [...new Set(kids.map(sumberPotong).filter(Boolean))].join(",");
  const loadLastJobs = async () => {
    if (!srcKey) { setLastJobs({ bySource: {}, byRoll: {} }); return; }
    try {
      const r = await axios.get(`${API}/rfid/print-jobs`, { params: { kind: "rfid_tag", source_in: srcKey, limit: 100 } });
      const m = { bySource: {}, byRoll: {} };
      (r.data.jobs || []).forEach((j) => {   // terbaru dulu
        if (!m.bySource[j.source]) m.bySource[j.source] = j;
        (j.items || []).forEach((it) => { if (it.roll_id && !m.byRoll[it.roll_id]) m.byRoll[it.roll_id] = j; });
      });
      setLastJobs(m);
    } catch (_) { /* tautan cetakan terakhir hanya pelengkap */ }
  };
  useEffect(() => { loadLastJobs(); }, [srcKey]); // eslint-disable-line react-hooks/exhaustive-deps

  /** Konfirmasi potong fisik → roll anak lahir tanpa tag. Mengembalikan true bila tercatat. */
  const cut = async (it, f = {}) => {
    const actual = f.actual !== undefined && f.actual !== "" ? num(f.actual) : null;
    const waste = f.waste !== undefined && f.waste !== "" ? (num(f.waste) || 0) : 0;
    const satuan = it.unit || "";
    const panjang = `${formatQty(actual ?? it.qty)} ${satuan}`.trim();
    if (!(await askConfirm({
      title: `Potong ${it.roll_no} ${panjang}?`,
      message: `Roll baru ${panjang} dibuat dari ${it.roll_no}${it.order_number ? ` untuk ${it.order_number}` : ""}`
        + `${waste ? `, susut ${formatQty(waste)} ${satuan}` : ""}. Potongan tidak bisa dibatalkan.`,
      confirmLabel: "Konfirmasi potong",
    }))) return false;
    setBusy(true); setError("");
    try {
      const r = await axios.post(`${API}/inventory/rolls/${it.roll_id}/reservations/${it.reservation_id}/cut`, {
        actual_length: actual, waste,
        waste_reason: (f.waste_reason || "").trim(),   // FIX-3b (K-B2b-06) — wajib bila susut > batas setelan
      });
      const anak = r.data.child;
      notifySuccess(`Potong tercatat: ${anak.roll_no}`, `${formatQty(anak.length_remaining)} ${anak.unit || satuan}. Pasang label baru, lalu cek labelnya sebelum dimuat.`);
      setLastChild(anak);
      await muat();
      return true;
    } catch (e) { setError(apiErrorText(e, "Potong belum tercatat.")); return false; } finally { setBusy(false); }
  };
  const verify = async (k, kode) => {
    setBusy(true); setError("");
    try {
      await axios.post(`${API}/inventory/rolls/${k.id}/verify-identity`, { scanned_code: kode || "" });
      notifySuccess(`Label ${k.roll_no} cocok`, "Roll siap dimuat.");
      await loadKids();
      return true;
    } catch (e) { setError(apiErrorText(e, "Label belum cocok.")); return false; } finally { setBusy(false); }
  };

  return { items, kids, error, setError, busy, loaded, lastChild, setLastChild, lastJobs, loadLastJobs, srcKey, cut, verify, muat };
}
