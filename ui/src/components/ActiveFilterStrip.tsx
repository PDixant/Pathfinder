import { Icon } from "./bits";

export type FilterChip = { id: string; label: string; onRemove: () => void };

/** Every active filter as a removable chip, plus Clear all. Hidden when nothing is set. */
export function ActiveFilterStrip({ chips, onClear }: { chips: FilterChip[]; onClear: () => void }) {
  if (!chips.length) return null;
  return (
    <div className="filter-strip" aria-label="Active filters">
      <ul>
        {chips.map((chip) => (
          <li key={chip.id}>
            <span className="filter-chip">
              <span>{chip.label}</span>
              <button type="button" aria-label={`Remove ${chip.label}`} onClick={chip.onRemove}>
                <Icon name="close" size={14} />
              </button>
            </span>
          </li>
        ))}
      </ul>
      <button type="button" className="text-button" onClick={onClear}>Clear all</button>
    </div>
  );
}
