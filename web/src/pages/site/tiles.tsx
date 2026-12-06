import { STAGES } from "../../api/types";
import { Icon, type IconName } from "../../components/Icon";
import { QualityBadges } from "../../components/ui";
import { shortHash, tonnes } from "../../lib/format";
import { STAGE_LABEL } from "../../lib/labels";
import { openGap, grid, PAIR, ribbon, useEvRunHash } from "./data";

/** One chip for every icon on the public site: same size, radius, stroke and ground. */
export function IconChip({ name, tone = "ink" }: { name: IconName; tone?: "ink" | "accent" }) {
  return (
    <span className="icon-chip" data-tone={tone} aria-hidden="true">
      <Icon name={name} />
    </span>
  );
}

export function TileHead({ icon, title, tone }: { icon: IconName; title: string; tone?: "ink" | "accent" }) {
  return (
    <div className="tile-head">
      <IconChip name={icon} tone={tone} />
      <span>{title}</span>
    </div>
  );
}

export function GridTile() {
  return (
    <>
      <TileHead icon="grid" title="Grid emission factor" />
      <span className="tile-figure num">
        {grid.base} <small>{grid.unit}</small>
      </span>
      <span className="tile-note">
        {grid.source?.publisher}, {grid.source?.edition}
      </span>
      <QualityBadges quality={grid.quality} />
    </>
  );
}

export function GapTile() {
  return (
    <>
      <span className="badge badge-source_required" style={{ justifySelf: "start" }}>
        <i /> SOURCE REQUIRED
      </span>
      <strong className="tile-title">{openGap.label}</strong>
      <span className="tile-note">Official runs stay blocked until it is sourced.</span>
    </>
  );
}

export function RibbonTile() {
  return (
    <>
      <TileHead icon="layers" title="Lifecycle ribbon" />
      <div className="tile-bars">
        {ribbon.map(({ v, b, total, name }) => (
          <div key={v.id} className="tile-bars-row">
            <span>{name}</span>
            <span className="mini-track" aria-hidden="true">
              {STAGES.map((st) => (
                <i key={st} style={{ flex: b.stages[st], ["--c" as string]: `var(--stage-${st})` }} title={STAGE_LABEL[st]} />
              ))}
            </span>
            <span className="num">{tonnes(total)} t</span>
          </div>
        ))}
      </div>
      <span className="tile-note">Illustrative model, not MOBIUS results.</span>
    </>
  );
}

export function HashTile() {
  const run = useEvRunHash();
  return (
    <>
      <TileHead icon="hash" title="Run snapshot" />
      <span className="tile-hash-value mono">{run ? `sha256 ${shortHash(run.hash)}` : "sha256 …"}</span>
      <span className="tile-note">{run ? run.id : "computing"} · reproduces in openLCA</span>
    </>
  );
}

export function VehicleTile({ which, caption = true }: { which: "ICE_PETROL" | "BEV"; caption?: boolean }) {
  const car = PAIR.find((p) => p.key === which)!;
  return (
    <figure className="photo-tile">
      <img src={car.photo.tile} alt={`${car.name}, representative photograph`} width={1200} height={675} loading="lazy" decoding="async" />
      {caption && (
        <figcaption>
          <span className="swatch" style={{ ["--c" as string]: car.series }} />
          <strong>{car.name}</strong>
          <span>{car.spec}</span>
        </figcaption>
      )}
    </figure>
  );
}

export function PhotoCredit() {
  return (
    <p className="photo-credit">
      Photos:{" "}
      {PAIR.map((c, i) => (
        <span key={c.key}>
          {i > 0 && "; "}
          <a href={c.photo.source} target="_blank" rel="noreferrer">
            {c.photo.reference}
          </a>
          , {c.photo.licence}
        </span>
      ))}
      . Cropped and colour-graded to match.
    </p>
  );
}
