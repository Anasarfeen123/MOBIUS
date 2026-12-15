import { Term } from "../../components/Tip";
import { Switch } from "../../components/ui";

/**
 * Live production graphs currently reject nonzero battery_replacement.
 * Keep the setting available only for the illustrative calculation path.
 * Never silently reset a previously selected replacement.
 */
export function BatteryReplacementControl({ supported, replacement, onChange }: {
  supported: boolean;
  replacement: 0 | 1;
  onChange: (replacement: 0 | 1) => void;
}) {
  return (
    <div className="toggle-row">
      <div>
        <strong><Term k="battery_replacement">One battery replacement</Term></strong>
        {supported ? (
          <span>Optional illustrative scenario; never assumed by default.</span>
        ) : (
          <span>Not available for this live inventory. A replacement pack and its end-of-life
            treatment are not yet modelled. The base case assumes no replacement.</span>
        )}
        {!supported && replacement === 1 && (
          <button type="button" className="btn btn-ghost btn-sm" onClick={() => onChange(0)}>
            Remove the replacement
          </button>
        )}
      </div>
      <Switch
        checked={replacement === 1}
        disabled={!supported}
        onChange={(checked) => { if (supported) onChange(checked ? 1 : 0); }}
        label={<span className="sr-only">One battery replacement</span>}
      />
    </div>
  );
}
