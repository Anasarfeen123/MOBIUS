import { useEffect, useMemo, useState, type ImgHTMLAttributes } from "react";
import { Icon } from "./Icon";
import { VehicleSketch } from "./VehicleSketch";
import { useData } from "../context/DataContext";
import { carImageProvider, carImageSources, type CarImageProvider, type CarQuery } from "../lib/carImages";
import { CUTOUT_SRCS } from "../data/vehiclePhotos";

/** How long a remote provider may take before the next source is tried; the bundled photo is never cut off. */
const LOAD_TIMEOUT_MS = 6000;

/**
 * A vehicle picture from the configured providers (see lib/carImages): tries each source in turn and
 * ends on the bundled photograph, then on a plain car glyph. `data-provider` says which one rendered.
 * While a source loads, a quiet placeholder holds the frame; a provider that does not answer within
 * a few seconds is skipped, so the card is never left empty.
 */
export function CarImage({
  query,
  alt,
  className,
  onProvider,
  subcategory,
  ...img
}: {
  query: CarQuery;
  alt: string;
  className?: string;
  onProvider?: (p: CarImageProvider | null) => void;
  /** With no photo at all, draw this body type instead of the generic glyph. */
  subcategory?: string;
} & Omit<ImgHTMLAttributes<HTMLImageElement>, "src" | "alt">) {
  const { internalAuthorized, mode } = useData();
  const localOnly = internalAuthorized || mode === "cached";
  const sources = useMemo(() => carImageSources(query, localOnly ? {} : undefined), [localOnly, query.make, query.model, query.year, query.powertrain, query.view, query.tile]); // eslint-disable-line react-hooks/exhaustive-deps
  const [i, setI] = useState(0);
  // Keyed by URL, so a cached image that loads before any effect runs still counts as loaded.
  const [loadedSrc, setLoadedSrc] = useState<string | null>(null);
  useEffect(() => setI(0), [sources]);
  useEffect(() => {
    if (i >= sources.length) onProvider?.(null);
  }, [i, sources.length]); // eslint-disable-line react-hooks/exhaustive-deps
  const src = i < sources.length ? sources[i] : null;
  const loaded = src !== null && loadedSrc === src;
  useEffect(() => {
    if (!src || loaded || i >= sources.length - 1) return;
    const t = setTimeout(() => setI((n) => (n === i ? n + 1 : n)), LOAD_TIMEOUT_MS);
    return () => clearTimeout(t);
  }, [src, loaded, i, sources.length]);

  if (src === null && subcategory)
    return (
      <span className={`vehicle-photo-fallback vehicle-photo-sketch vehicle-plate ${className ?? ""}`} aria-hidden="true">
        <VehicleSketch subcategory={subcategory} />
      </span>
    );
  if (src === null)
    return (
      <span className={`vehicle-photo-fallback ${className ?? ""}`} aria-hidden="true">
        <Icon name="CAR" />
        <small>No photo</small>
      </span>
    );
  return (
    <>
      {!loaded && (
        <span className="vehicle-photo-loading" aria-hidden="true">
          <Icon name="CAR" />
        </span>
      )}
      <img
        {...img}
        className={className}
        src={src}
        alt={alt}
        data-provider={carImageProvider(src)}
        data-cutout={CUTOUT_SRCS.has(src) || undefined}
        data-loaded={loaded || undefined}
        onLoad={() => {
          setLoadedSrc(src);
          onProvider?.(carImageProvider(src));
        }}
        onError={() => setI((n) => n + 1)}
      />
    </>
  );
}
