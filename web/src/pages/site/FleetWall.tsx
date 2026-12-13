import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { Icon } from "../../components/Icon";
import { VehicleSketch } from "../../components/VehicleSketch";
import { MODEL_PHOTOS } from "../../data/vehiclePhotos";

/*
  The catalogue beyond the Nexon pair, as two slow drifting rows of plates. Named models carry their
  photograph (every one credited below the wall); representative and sector-average entries carry a
  drawing of their body type, because no single model's photo would be true of them.

  The rows drift only while on screen, pause under the pointer or keyboard focus, and stand still
  under prefers-reduced-motion, where the wall becomes a plain wrapped grid.
*/

const BODY_TYPES: { code: string; label: string }[] = [
  { code: "2W_SCOOTER", label: "Scooter" },
  { code: "2W_MOTORCYCLE", label: "Motorcycle" },
  { code: "3W_PASSENGER", label: "Passenger auto" },
  { code: "3W_GOODS", label: "Goods three-wheeler" },
  { code: "3W_ERICKSHAW", label: "E-rickshaw" },
  { code: "LGV_PICKUP", label: "Pickup" },
  { code: "LGV_VAN", label: "Van" },
  { code: "BUS_CITY", label: "City bus" },
  { code: "BUS_SCHOOL", label: "School bus" },
  { code: "MHGV_RIGID", label: "Rigid truck" },
  { code: "MHGV_TIPPER", label: "Tipper" },
  { code: "MHGV_TRACTOR", label: "Tractor-trailer" },
];

type Plate = {
  key: string;
  title: string;
  kind: string;
  photo?: string;
  sketch?: string;
};

function plates(): [Plate[], Plate[]] {
  const photos: Plate[] = MODEL_PHOTOS.map((p) => ({
    key: p.id,
    title: p.label,
    kind: p.bodyLabel,
    photo: p.tile,
  }));
  const sketches: Plate[] = BODY_TYPES.map((b) => ({
    key: b.code,
    title: `Representative ${b.label.toLowerCase()}`,
    kind: "Body-type drawing",
    sketch: b.code,
  }));
  // Interleave a drawing after every four photos so both kinds of entry show in each row.
  const mixed: Plate[] = [];
  let s = 0;
  photos.forEach((p, i) => {
    mixed.push(p);
    if (i % 4 === 3 && s < sketches.length) mixed.push(sketches[s++]);
  });
  while (s < sketches.length) mixed.push(sketches[s++]);
  const half = Math.ceil(mixed.length / 2);
  return [mixed.slice(0, half), mixed.slice(half)];
}

function PlateCard({ p, hidden }: { p: Plate; hidden?: boolean }) {
  return (
    <figure className="fleet-plate" aria-hidden={hidden || undefined}>
      <div className="vehicle-plate">
        {p.photo ? (
          <img
            src={p.photo}
            alt={hidden ? "" : p.title}
            width={960}
            height={540}
            loading="lazy"
            decoding="async"
          />
        ) : (
          <VehicleSketch subcategory={p.sketch!} />
        )}
      </div>
      <figcaption>
        <strong>{p.title}</strong>
        <span>{p.kind}</span>
      </figcaption>
    </figure>
  );
}

function Row({ items, reverse }: { items: Plate[]; reverse?: boolean }) {
  return (
    <div
      className="fleet-row"
      data-reverse={reverse || undefined}
      style={{ ["--n" as string]: items.length }}
    >
      <div className="fleet-track">
        {items.map((p) => (
          <PlateCard key={p.key} p={p} />
        ))}
        {/* The second copy makes the loop seamless; it is hidden from assistive technology. */}
        {items.map((p) => (
          <PlateCard key={`${p.key}-copy`} p={p} hidden />
        ))}
      </div>
    </div>
  );
}

export function FleetWall() {
  const [a, b] = plates();
  const ref = useRef<HTMLElement>(null);
  const [onScreen, setOnScreen] = useState(false);
  useEffect(() => {
    const el = ref.current;
    if (!el || typeof IntersectionObserver === "undefined") return;
    const io = new IntersectionObserver(
      ([e]) => setOnScreen(e.isIntersecting),
      { rootMargin: "120px 0px" },
    );
    io.observe(el);
    return () => io.disconnect();
  }, []);
  return (
    <section
      ref={ref}
      className="fleet"
      aria-labelledby="fleet-title"
      data-playing={onScreen || undefined}
    >
      <div className="section-head">
        <h2 id="fleet-title">
          Every vehicle on <em className="serif">file</em>
        </h2>
        <p>
          The research catalogue runs from scooters and autos to buses and
          40-tonne trucks. Named models show a photograph; representative and
          sector-average entries show a drawing of their body type.
        </p>
      </div>
      <div className="fleet-wall">
        <Row items={a} />
        <Row items={b} reverse />
      </div>
      <p className="fleet-foot">
        <Link to="/app/database">
          Browse the vehicle database <Icon name="arrowRight" />
        </Link>
        <span>
          Photos from Wikimedia Commons under Creative Commons or public-domain
          terms, colour-graded and cropped to 16:9 (
          <a href="/vehicles/ATTRIBUTION.md">photographers and licences</a>). A
          photo shows the model family, not the exact trim or year on record.
        </span>
      </p>
    </section>
  );
}
