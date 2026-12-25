/**
 * persetujuanHp — baris tab Persetujuan di HP: SEMUA jenis yang menunggu, dari sumber yang sama dengan Pusat Persetujuan
 * dan angka beranda (`/approvals/backlog` = jumlah per jenis, `/approvals/queue-board/{jenis}` = dokumennya).
 *
 * Tiap baris menyebut cara memutusnya (`putus`), selebihnya dibuka di layar kerjanya:
 *   "harga" · "khusus"  dialog bersama `services/approvalDecisions` (Tolak dan Setujui)
 *   "dokumen"           jendela keputusan Pusat Persetujuan (rincian, Setujui, Tolak)
 *   "tahap"             jendela keputusan antrean lintas tahap (ACC desain, permintaan pembelian, klaim makloon)
 *   "kendala"           jendela barang gudang tidak sesuai (terima yang ada, tunggu sisanya, jumlah lain)
 *   "langsung"          satu keputusan yang ditawarkan server di baris itu
 *   ""                  belum bisa diputus dari sini
 * Boleh tidaknya tetap diputus server.
 */
import { useCallback, useEffect, useRef, useState } from "react";
import axios, { API } from "../../services/apiClient";
import { useLive } from "../../hooks/useLive";
import { apiErrorText } from "../../utils/apiError";
import { tanpaKode } from "../../utils/tanpaKode";
import { can } from "../../config/roles";
import { docLinkTarget } from "../sales_admin/workDeskApi";
import { CAN_DECIDE, KIND_META } from "../approvals/approvalInboxData";
import { QUEUE_DOC_TYPE } from "../approvals/inboxTabs";
import { hariSejak, judulBaris, muatAntrean, namaAntrean } from "../approvals/queueActions";
import { STAGE_META } from "../approvals/myApprovalsParts";

/** Antrean yang diputus lewat jendela keputusan Pusat Persetujuan → jenis dokumennya di sana. */
const JENIS_DOKUMEN = { purchase_order: "po", sales_return: "sales_return", purchase_return: "purchase_return", cycle_count: "cycle", credit_override: "credit" };
const TAHAP_DI_SINI = ["design_acc", "purchase_request", "makloon_claim"];
/** Antrean → jenis dokumen yang dibuka langsung di layarnya (yang tidak disebut: layarnya saja, dengan saringannya). */
const JENIS_TAUTAN = { ...QUEUE_DOC_TYPE, sales_order: "sales_order", so_cancel: "sales_order", purchase_order: "purchase_order", price: "price_approval",
  sales_return: "sales_return", purchase_return: "purchase_return", cycle_count: "cycle_count", cash_advance: "cash_advance", makloon_claim: "makloon_order" };
/** Tautan dokumen satu baris untuk `openDocument`, atau `null`. */
export const tautanBaris = (b) => (b.link?.view ? b.link : docLinkTarget({ ref_type: JENIS_TAUTAN[b.jenis], ref_id: b.id, number: b.nomor || b.row?.number || "" }));
const LANGKAH_PESANAN = /^\/sales-orders\/([^/]+)\/approvals\/([^/]+)\/decide$/;
const SEBARIS = 20;   // dokumen yang dimuat lebih dulu di "Semua jenis"
const SEKALIGUS = 3;

/** Baris papan server → baris HP. `bantu` = { prices, specials, tahap: Map(id → butir), perms, canPrice, canSpecial }. */
export function barisPapan(row, q, bantu) {
  const { prices, specials, tahap, perms, canPrice, canSpecial } = bantu;
  const nomorAsli = row.number && row.number !== row.id ? row.number : "";
  const judulAsli = row.title && row.title !== "—" ? judulBaris(row.title) : "";
  // Izin kredit: nomornya nama pelanggan, judulnya alasan.
  const [judul, nomor] = q.key === "credit_override" ? [nomorAsli, judulAsli] : [judulAsli || nomorAsli, judulAsli ? nomorAsli : ""];
  const dasar = { id: row.id, jenis: q.key, nama: namaAntrean(q.label), judul, nomor, ket: [nomor, tanpaKode(row.note)].filter(Boolean).join(" · "), alasan: tanpaKode(row.note),
    nilai: row.amount > 0 ? row.amount : null, hari: row.days_waiting, link: row.link, view: q.view, preset: q.preset, row, putus: "", dok: null };
  if (q.key === "price") {
    const p = (prices || []).find((x) => x.id === row.id);
    return p ? barisHarga(p, { ...dasar, putus: canPrice ? "harga" : "" }) : dasar;
  }
  if (q.key === "special_order") {
    const s = (specials || []).find((x) => x.id === row.id);
    return { ...(s ? barisKhusus(s, dasar) : dasar), putus: s && canSpecial ? "khusus" : "" };
  }
  const t = tahap?.get(row.id);
  if (t && TAHAP_DI_SINI.includes(t.stage)) return { ...dasar, putus: "tahap", dok: t };
  const so = row.action && LANGKAH_PESANAN.exec(row.action.path || "");
  if (so) return { ...dasar, putus: "dokumen", dok: { isSO: true, kind: "so_nilai", orderId: so[1], id: so[2], title: nomorAsli, subtitle: judulAsli, amount: dasar.nilai, role: row.role } };
  if (q.key === "wms_escalation" && row.tugas) return { ...dasar, putus: can(perms, "wms", "approve") ? "kendala" : "" };
  const kind = JENIS_DOKUMEN[q.key];
  if (kind && can(perms, ...CAN_DECIDE[kind])) return { ...dasar, putus: "dokumen", dok: { kind, id: row.id, title: nomorAsli || judul, subtitle: nomorAsli ? judulAsli : "", amount: dasar.nilai, role: row.role } };
  return row.action && !row.action.blocked_reason ? { ...dasar, putus: "langsung" } : { ...dasar, tertahan: row.action?.blocked_reason || "" };
}

export const barisHarga = (p, dasar = {}) => ({ id: p.id, jenis: "price", nama: "Harga khusus", view: "price-approvals", putus: "harga", row: p, ...dasar,
  judul: p.customer_name || dasar.judul || "Harga khusus", ket: p.product_name || dasar.ket || "", nilai: p.requested_price ?? dasar.nilai ?? null, satuan: p.unit ? `/${p.unit}` : "",
  hari: dasar.hari ?? hariSejak(p.created_at), dok: p });
export const barisKhusus = (s, dasar = {}) => ({ id: s.id, jenis: "special_order", nama: "Pesanan khusus", view: "special-orders", putus: "khusus", row: s, ...dasar,
  judul: s.customer_name || dasar.judul || "Pesanan khusus", ket: [s.number, s.custom_item?.description].filter(Boolean).join(" · "),
  nilai: dasar.nilai ?? (Number(s.total_amount) > 0 ? s.total_amount : null), hari: dasar.hari ?? hariSejak(s.created_at), dok: s });
/** Butir antrean lintas tahap (`/approvals/my-queue`) → baris HP, dipakai bila ringkasan antrean tidak terbaca. */
export const barisTahap = (it) => ({ id: it.id, jenis: it.stage || "tahap", nama: (it.doc_type === "makloon_order" && it.doc_label) || STAGE_META[it.stage]?.label || it.stage_label || "Dokumen lain", view: it.view, row: it, dok: it,
  putus: TAHAP_DI_SINI.includes(it.stage) ? "tahap" : "", judul: it.title || it.customer_name || it.doc_number || it.number || "Dokumen", nomor: it.doc_number || it.number || "",
  ket: [it.doc_number || it.number, it.customer_name].filter((x) => x && x !== it.title).join(" · "), nilai: Number(it.amount) > 0 ? it.amount : null, hari: hariSejak(it.requested_at || it.created_at) });

export const metaDokumen = (b) => ({ ...KIND_META[b.dok?.kind], label: b.nama });

/** Jumlah per jenis (untuk lencana dan pilihan jenis) + isi jenis yang sudah dimuat. */
export function useAntreanHp(aktif) {
  const [ringkas, setRingkas] = useState(null);
  const [gagal, setGagal] = useState("");
  const [isi, setIsi] = useState({});
  const [sibuk, setSibuk] = useState(false);
  const [memuat, setMemuat] = useState(!!aktif);   // jawaban pertama belum tiba
  const isiRef = useRef(isi);
  isiRef.current = isi;
  const hidup = useRef(true);
  useEffect(() => { hidup.current = true; return () => { hidup.current = false; }; }, []);

  const muatJenis = useCallback(async (keys) => {
    if (!keys.length) return;
    setSibuk(true);
    const hasil = await Promise.all(keys.map((k) => muatAntrean(k).then((r) => [k, r || { rows: [], hidden: 0 }]).catch((e) => [k, { rows: [], hidden: 0, gagal: apiErrorText(e, "Belum bisa dimuat.") }])));
    if (!hidup.current) return;
    setIsi((lama) => ({ ...lama, ...Object.fromEntries(hasil) }));
    setSibuk(false);
  }, []);
  /** Muat ulang jumlahnya; jenis yang sudah tampil dimuat lagi hanya bila jumlahnya berubah (atau disebut di `paksa`). */
  const segarkan = useCallback(async (paksa = "") => {
    if (!aktif) return;
    try {
      const { data } = await axios.get(`${API}/approvals/backlog`);
      if (!hidup.current) return;
      const ok = Array.isArray(data?.items) && typeof data.total === "number";
      setRingkas(ok ? data : null); setGagal("");
      const jumlah = Object.fromEntries((ok ? data.items : []).map((q) => [q.key, q.count]));
      await muatJenis(Object.keys(isiRef.current).filter((k) => k === paksa || (jumlah[k] || 0) !== isiRef.current[k].rows.length + isiRef.current[k].hidden));
    } catch (e) { if (hidup.current) setGagal(apiErrorText(e, "Antrean tidak bisa dimuat.")); } finally { if (hidup.current) setMemuat(false); }
  }, [aktif, muatJenis]);
  useEffect(() => { segarkan(); }, [segarkan]);
  useLive(["approvals"], () => segarkan(), { enabled: aktif });

  /** Jenis yang belum dimuat dan masih dibutuhkan layar: satu jenis yang dipilih, semua (saat mencari), atau secukupnya. */
  const penuhi = useCallback((jenis, { semua = false, sampai = SEBARIS } = {}) => {
    if (!ringkas || sibuk) return;
    const belum = ringkas.items.filter((q) => (!jenis || q.key === jenis) && !isi[q.key]);
    if (!belum.length) return;
    const termuat = ringkas.items.reduce((s, q) => s + (isi[q.key]?.rows.length || 0), 0);
    if (jenis || semua || termuat < sampai) muatJenis(belum.slice(0, SEKALIGUS).map((q) => q.key));
  }, [ringkas, sibuk, isi, muatJenis]);
  return { ringkas, gagal, isi, memuat: memuat || sibuk, segarkan, penuhi, SEBARIS };
}
