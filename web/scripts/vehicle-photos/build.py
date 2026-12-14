#!/usr/bin/env python3
"""
Build the vehicle photo set for the website from manifest.json.

Each manifest entry names one picture of a named model family, checked by eye to show that model, and the
page it came from (manufacturer, CarWale/BikeWale, CarDekho/BikeDekho, 91trucks). The script downloads each
picture once (cached in .cache/, not committed) and gives every one the same frame:

  * studio shots (transparent PNG, or a flat white/grey backdrop) become cut-outs: the backdrop is removed,
    its light floor shadow becomes a soft dark one (so it reads on the dark theme too), stray marks beside
    the vehicle are dropped, and the vehicle is trimmed, scaled to fit a fixed box and stood on a common
    ground line in a transparent 1200 x 675 canvas, so every vehicle sits at the same place and scale;
  * photos with a real scene behind the vehicle are cropped to 16:9 at 1200 x 675 instead.

Both get the same mild colour grade. It writes:
  web/public/vehicles/models/<id>.webp
  web/src/data/modelPhotos.generated.ts
  web/public/vehicles/SOURCES.md      (where each picture came from, for tracing a wrong match)

Usage (from the repository root): python3 -I web/scripts/vehicle-photos/build.py [id ...]
Needs numpy, scipy and Pillow.
"""
import json, os, sys, time, urllib.request

import numpy as np
from PIL import Image, ImageEnhance, ImageOps
from scipy import ndimage

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = os.path.dirname(os.path.dirname(HERE))
OUT = os.path.join(WEB, "public", "vehicles", "models")
CACHE = os.path.join(HERE, ".cache")
TS = os.path.join(WEB, "src", "data", "modelPhotos.generated.ts")
SOURCES = os.path.join(WEB, "public", "vehicles", "SOURCES.md")
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}

W, H = 1200, 675          # output canvas, 16:9
BOX_W, BOX_H = 1060, 540  # largest a cut-out vehicle may be
GROUND = 640              # y of the lowest vehicle pixel (the shared ground line)
MAX_UPSCALE = 1.8         # small originals stay a little smaller rather than turn soft


def fetch(url: str, dst: str) -> None:
    if os.path.exists(dst) and os.path.getsize(dst) > 2048:
        return
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
                data = r.read()
            if len(data) > 2048 and not data.lstrip().startswith(b"<"):
                open(dst, "wb").write(data)
                return
        except Exception as e:  # network hiccup or rate limit: wait and retry
            print(f"  {e} for {url}", file=sys.stderr)
        time.sleep(5 * (attempt + 1))
    raise SystemExit(f"could not download {url}")


def load(src: str) -> np.ndarray:
    """RGBA float array 0-255, EXIF orientation applied."""
    im = ImageOps.exif_transpose(Image.open(src))
    return np.asarray(im.convert("RGBA"), dtype=np.float32)


def kind_of(px: np.ndarray) -> str:
    """'alpha' (already cut out), 'flat' (plain studio backdrop) or 'scene' (a real background)."""
    h, w = px.shape[:2]
    k = max(8, min(h, w) // 60)
    corners = [px[:k, :k], px[:k, -k:], px[-k:, :k], px[-k:, -k:]]
    if all(c[..., 3].mean() < 13 for c in corners):
        return "alpha"
    means = [c[..., :3].mean() for c in corners]
    if all(m > 200 and c[..., :3].std() < 6 for m, c in zip(means, corners)) and max(means) - min(means) < 14:
        return "flat"
    return "scene"


def remove_backdrop(px: np.ndarray, see_through: bool = False, fix_floor: bool = True) -> np.ndarray | None:
    """Clear a flat studio backdrop. Light grey floor shadow under the vehicle becomes a soft dark shadow,
    so it reads on both the light and the dark theme. None when the backdrop is not really separable."""
    h, w = px.shape[:2]
    rgb = px[..., :3]
    edge = np.concatenate([rgb[0], rgb[-1], rgb[:, 0], rgb[:, -1]])
    bg = np.median(edge, axis=0)
    dist = np.abs(rgb - bg).max(axis=2)

    def touching_border(mask: np.ndarray) -> np.ndarray:
        lab, _ = ndimage.label(mask)
        ids = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
        return np.isin(lab, ids[ids > 0])

    core = touching_border(dist < 16)          # the backdrop itself
    if core.mean() < 0.12:
        return None
    rows = np.where((~core).any(axis=1))[0]
    top, bottom = rows[0], rows[-1]
    # Light floor patches the shadow rings off from the border: body panels never reach the ground line
    # (the tyres do), so a light region that touches the lowest rows is floor, not vehicle.
    lab, n = ndimage.label((dist < 48) & ~core)
    floor_ids = np.unique(lab[int(bottom - 0.03 * (bottom - top)): bottom + 1])
    floor = np.isin(lab, floor_ids[floor_ids > 0])
    # ...and a light patch boxed in between the wheels: wholly inside the band under the vehicle.
    band_top = int(bottom - 0.22 * (bottom - top))
    for i, sl in enumerate(ndimage.find_objects(lab), start=1):
        if sl is not None and sl[0].start >= band_top:
            floor |= lab == i
    soft = (touching_border(dist < 48) & ~core) | floor  # halo and floor shadow, between backdrop and vehicle
    out = px.copy()
    out[core, 3] = 0
    band = np.zeros_like(core)
    band[int(bottom - 0.22 * (bottom - top)):, :] = True  # under the vehicle
    # Also anything light that lies beside the vehicle's own outline in its row: a shadow spreading sideways.
    # Light pixels inside the outline (a white car's panels) are left alone.
    body = dist >= 48
    cols = np.arange(w)[None, :]
    has = body.any(axis=1)
    left = np.where(has, body.argmax(axis=1), w)[:, None]
    right = np.where(has, w - 1 - body[:, ::-1].argmax(axis=1), -1)[:, None]
    beside = (cols < left) | (cols > right)
    shadow = soft & (band | beside)
    lum = rgb.mean(axis=2)
    dark = np.clip((bg.mean() - lum) / max(bg.mean(), 1) * 2.4, 0, 0.55)
    out[shadow, :3] = 0
    out[shadow, 3] = dark[shadow] * 255
    if see_through:
        # A two- or three-wheeler's frame encloses gaps that show the backdrop: clear them. Not for cars,
        # whose white panels can be as light as the backdrop.
        lab, _ = ndimage.label((dist < 10) & (out[..., 3] > 200))
        sizes = np.bincount(lab.ravel())
        holes = np.isin(lab, np.where(sizes >= 60)[0][1:])
        out[holes, 3] = 0
    return floor_pass(rgb, out) if fix_floor else out


def floor_pass(rgb: np.ndarray, out: np.ndarray) -> np.ndarray:
    """Floor the first pass kept as vehicle: a smooth, neutral, light region in the lower part of the picture
    that joins the cleared backdrop. Silver paint is left alone: it is not smooth where it meets the floor."""
    lum = rgb.mean(axis=2)
    opaque = out[..., 3] > 200
    rows = np.where(opaque.any(axis=1))[0]
    if not len(rows):
        return out
    top, bottom = rows[0], rows[-1]
    neutral = (rgb.max(axis=2) - rgb.min(axis=2)) < 14
    mean = ndimage.uniform_filter(lum, 5)
    spread = np.sqrt(np.maximum(ndimage.uniform_filter(lum**2, 5) - mean**2, 0))
    lower = np.zeros_like(opaque)
    lower[int(top + 0.62 * (bottom - top)):, :] = True
    light = opaque & neutral & (lum > 120) & lower
    lab, _ = ndimage.label(light & (spread < 5))
    cleared = ndimage.binary_dilation(~opaque, iterations=6)
    ids = np.unique(lab[cleared & (lab > 0)])
    floor = ndimage.binary_dilation(np.isin(lab, ids), iterations=4, mask=light)
    out = out.copy()
    out[floor, :3] = 0
    out[floor, 3] = np.clip((245 - lum[floor]) / 245 * 2.4, 0, 0.55) * 255
    return out


def clean_specks(px: np.ndarray) -> np.ndarray:
    """Drop small detached marks (a site watermark beside the vehicle), keeping the vehicle and its shadow."""
    solid = px[..., 3] > 24
    lab, n = ndimage.label(solid, structure=np.ones((3, 3)))
    if n > 1:
        sizes = ndimage.sum(solid, lab, range(1, n + 1))
        keep = np.isin(lab, 1 + np.where(sizes >= 0.01 * sizes.max())[0])
        px = px.copy()
        px[solid & ~keep, 3] = 0
    return px


def graded(im: Image.Image) -> Image.Image:
    return ImageEnhance.Color(im).enhance(0.9)


def cutout(px: np.ndarray, dst: str) -> None:
    px = clean_specks(px)
    ys, xs = np.where(px[..., 3] > 8)
    px = px[ys.min(): ys.max() + 1, xs.min(): xs.max() + 1]
    h, w = px.shape[:2]
    scale = min(BOX_W / w, BOX_H / h, MAX_UPSCALE)
    nw, nh = round(w * scale), round(h * scale)
    rgba = Image.fromarray(px.round().clip(0, 255).astype(np.uint8), "RGBA").resize((nw, nh), Image.LANCZOS)
    r, g, b, a = rgba.split()
    rgba = Image.merge("RGBA", (*graded(Image.merge("RGB", (r, g, b))).split(), a))
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.alpha_composite(rgba, ((W - nw) // 2, GROUND - nh))
    canvas.save(dst, "WEBP", quality=82, alpha_quality=90, method=6)


def scene(px: np.ndarray, dst: str) -> None:
    im = Image.fromarray(px[..., :3].round().clip(0, 255).astype(np.uint8), "RGB")
    im = graded(ImageOps.fit(im, (W, H), Image.LANCZOS))
    im.save(dst, "WEBP", quality=80, method=6)


def ts_str(s: str) -> str:
    return json.dumps(s, ensure_ascii=False)


def main() -> None:
    manifest = json.load(open(os.path.join(HERE, "manifest.json")))
    only = set(sys.argv[1:])
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(CACHE, exist_ok=True)
    seen: dict[str, str] = {}
    for e in manifest:
        if e["image"] in seen:
            raise SystemExit(f"{e['id']}: same picture as {seen[e['image']]}; point both records at one entry instead")
        seen[e["image"]] = e["id"]
        if only and e["id"] not in only:
            continue
        ext = os.path.splitext(e["image"].split("?")[0])[1].lower() or ".jpg"
        src = os.path.join(CACHE, e["id"] + ext)
        fetch(e["image"], src)
        dst = os.path.join(OUT, e["id"] + ".webp")
        px = load(src)
        k = kind_of(px)
        wheels = any(w in e["body"].lower() for w in ("scooter", "motorcycle", "auto", "three-wheeler"))
        cut = px if k == "alpha" else remove_backdrop(px, see_through=wheels, fix_floor=not e.get("keep_floor")) if k == "flat" else None
        e["frame"] = "scene" if cut is None else "cutout"
        cutout(cut, dst) if cut is not None else scene(px, dst)
        print(f"{e['id']:24} {k:6} -> {e['frame']}", file=sys.stderr)
    if only:
        return  # a partial rebuild leaves the generated list alone

    lines = [
        "// Generated by web/scripts/vehicle-photos/build.py from manifest.json. Do not edit by hand.",
        'import type { ModelPhoto } from "./vehiclePhotos";',
        "",
        "export const MODEL_PHOTOS: ModelPhoto[] = [",
    ]
    for e in manifest:
        tile = f"/vehicles/models/{e['id']}.webp"
        extra = (", raw: true" if e.get("raw") else "") + (", pair: true" if e.get("pair") else "")
        lines.append(
            "  { "
            + f"id: {ts_str(e['id'])}, brand: {ts_str(e['brand'])}, model: /{e['model']}/i{extra}, label: {ts_str(e['label'])}, "
            + f"bodyLabel: {ts_str(e['body'])}, src: {ts_str(tile)}, tile: {ts_str(tile)}, cutout: {'true' if e['frame'] == 'cutout' else 'false'} }},"
        )
    lines.append("];")
    open(TS, "w").write("\n".join(lines) + "\n")

    rows = ["# Vehicle photo sources", "",
            "Where each picture in `models/` came from, so a wrong match can be traced and fixed. Each was checked by eye",
            "to show the named model family; it is not the exact trim, year or powertrain on record. Built by",
            "`web/scripts/vehicle-photos/build.py` from `manifest.json`.", ""]
    for e in sorted(manifest, key=lambda e: e["label"]):
        rows.append(f"- `models/{e['id']}.webp`: {e['label']} · {e['page']}")
    open(SOURCES, "w").write("\n".join(rows) + "\n")
    print(f"{len(manifest)} photos", file=sys.stderr)


if __name__ == "__main__":
    main()
