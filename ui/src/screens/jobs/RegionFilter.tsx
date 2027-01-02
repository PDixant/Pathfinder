import { useState } from "react";
import { Popover, PopoverPopup, PopoverTrigger } from "../../components/ui/popover";

type Props = { regions: string[]; value: string[]; onChange: (v: string[]) => void };

export function RegionChecks({ regions, value, onChange }: Props) {
  const selected = new Set(value);
  return regions.map((r) => (
    <label key={r} className="check">
      <input type="checkbox" checked={selected.has(r)}
        onChange={(e) => onChange(e.target.checked ? [...value, r] : value.filter((x) => x !== r))} />
      {r}
    </label>
  ));
}

/** Regions are several at once, so they get their own small menu of checkboxes. */
export function RegionFilter({ regions, value, onChange }: Props) {
  const [open, setOpen] = useState(false);
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger className={`button small jobs-filter ${value.length ? "is-set" : ""}`}>
        Region: {value.length === 0 ? "Any" : value.length === 1 ? value[0] : `${value.length} regions`}
      </PopoverTrigger>
      <PopoverPopup align="start">
        <div className="checks" role="group" aria-label="Regions">
          <RegionChecks regions={regions} value={value} onChange={onChange} />
        </div>
        {value.length > 0 && <button className="text-button" onClick={() => onChange([])}>Any region</button>}
      </PopoverPopup>
    </Popover>
  );
}
