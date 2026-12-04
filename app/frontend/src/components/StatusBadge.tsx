import { FR } from "../strings";

/** "en vigueur" / "abrogé" - the one piece of metadata a reader must not miss. */
export function StatusBadge({ statut }: { statut: string | null | undefined }) {
  const repealed = statut != null && statut !== "" && statut !== "en vigueur";
  const label = repealed ? (statut ?? FR.statusRepealed) : FR.statusInForce;
  return (
    <span
      className={[
        "inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-semibold uppercase tracking-wide",
        repealed
          ? "bg-amber-100 text-amber-900 dark:bg-amber-900 dark:text-amber-100"
          : "bg-emerald-100 text-emerald-900 dark:bg-emerald-900 dark:text-emerald-100",
      ].join(" ")}
    >
      <span aria-hidden="true">{repealed ? "⚠" : "✓"}</span>
      {label}
    </span>
  );
}
