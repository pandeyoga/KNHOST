/** Kunjungan Sales (menu `hr-visits`) — isinya `features/kunjungan/KunjunganView`, sama dengan aplikasi HP (G6-D). */
import KunjunganView from "../kunjungan/KunjunganView";

export default function VisitsView({ currentUser, selectedEntity }) {
  return <KunjunganView currentUser={currentUser} selectedEntity={selectedEntity} />;
}
