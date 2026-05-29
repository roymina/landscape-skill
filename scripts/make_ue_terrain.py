#!/usr/bin/env python3
"""Generate Unreal Engine terrain import files from DEM and satellite rasters."""

from __future__ import annotations

import argparse
import glob
import json
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


VALID_HEIGHT_SIZES = [505, 1009, 2017, 4033, 8129]


def run(
    cmd: list[str],
    *,
    input_text: str | None = None,
    env: dict[str, str] | None = None,
    quiet: bool = False,
) -> str:
    print("+ " + " ".join(f'"{c}"' if " " in c else c for c in cmd), flush=True)
    proc = subprocess.run(
        cmd,
        input=input_text,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        env=env,
        check=False,
    )
    if proc.stdout and not quiet:
        print(proc.stdout, end="" if proc.stdout.endswith("\n") else "\n")
    if proc.returncode != 0:
        raise RuntimeError(f"Command failed with exit code {proc.returncode}: {' '.join(cmd)}")
    return proc.stdout


def find_exe(name: str, gdal_bin: Path | None = None) -> str:
    candidates: list[Path] = []
    if gdal_bin:
        candidates.append(gdal_bin / name)
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    for pattern in [r"C:\Program Files\QGIS*\bin", r"C:\OSGeo4W\bin"]:
        candidates.extend(Path(p) / name for p in sorted(glob.glob(pattern), reverse=True))
    for candidate in candidates:
        if candidate.exists():
            return str(candidate)
    raise FileNotFoundError(f"Could not find {name}. Install QGIS/GDAL or pass --gdal-bin.")


def resolve_gdal_bin(value: str | None) -> Path | None:
    if value:
        path = Path(value)
        if not path.exists():
            raise FileNotFoundError(f"--gdal-bin does not exist: {path}")
        return path
    env = os.environ.get("GDAL_BIN")
    if env:
        path = Path(env)
        if path.exists():
            return path
    for pattern in [r"C:\Program Files\QGIS*\bin", r"C:\OSGeo4W\bin"]:
        matches = sorted((Path(p) for p in glob.glob(pattern)), reverse=True)
        if matches:
            return matches[0]
    return None


def qgis_python_env(gdal_bin: Path | None) -> tuple[str | None, str | None, dict[str, str] | None]:
    if not gdal_bin:
        return None, None, None
    qgis_root = gdal_bin.parent if gdal_bin.name.lower() == "bin" else None
    if not qgis_root or not qgis_root.exists():
        return None, None, None
    py = qgis_root / "bin" / "python.exe"
    pan = qgis_root / "apps" / "Python312" / "Scripts" / "gdal_pansharpen.py"
    pyhome = qgis_root / "apps" / "Python312"
    if not py.exists() or not pan.exists() or not pyhome.exists():
        return None, None, None
    env = os.environ.copy()
    env["PATH"] = (
        f"{qgis_root / 'bin'};{qgis_root / 'apps' / 'Python312' / 'Scripts'};"
        f"{qgis_root / 'apps' / 'Python312'};{qgis_root / 'apps' / 'gdal' / 'bin'};"
        + env.get("PATH", "")
    )
    env["PYTHONHOME"] = str(pyhome)
    env["PYTHONPATH"] = f"{pyhome / 'Lib'};{pyhome / 'Lib' / 'site-packages'}"
    return str(py), str(pan), env


def utm_epsg(lon: float, lat: float) -> int:
    zone = int(math.floor((lon + 180.0) / 6.0) + 1)
    zone = max(1, min(60, zone))
    return (32600 if lat >= 0 else 32700) + zone


def transform_point(gdaltransform: str, lon: float, lat: float, target_epsg: int) -> tuple[float, float]:
    out = run(
        [gdaltransform, "-s_srs", "EPSG:4326", "-t_srs", f"EPSG:{target_epsg}"],
        input_text=f"{lon} {lat}\n",
    )
    parts = out.strip().split()
    if len(parts) < 2:
        raise RuntimeError(f"Could not parse gdaltransform output: {out}")
    return float(parts[0]), float(parts[1])


def sanitize_basename(value: str | None, output_dir: Path) -> str:
    raw = value or output_dir.name or "UETerrain"
    raw = re.sub(r"[^A-Za-z0-9_-]+", "_", raw).strip("_")
    return raw or "UETerrain"


def find_band(sat_dir: Path, band: str) -> Path | None:
    pattern = re.compile(rf"(^|[_-]){re.escape(band.upper())}($|[_-])")
    for path in sorted(sat_dir.iterdir()):
        if not path.is_file() or path.suffix.lower() not in [".tif", ".tiff"]:
            continue
        if pattern.search(path.stem.upper()):
            return path
    return None


def gdal_json(gdalinfo: str, path: Path, *extra: str) -> dict:
    out = run([gdalinfo, "-json", *extra, str(path)], quiet=True)
    return json.loads(out)


def band_stats(gdalinfo: str, path: Path) -> tuple[float, float]:
    info = gdal_json(gdalinfo, path, "-stats")
    band = info["bands"][0]
    min_value = band.get("minimum", band.get("min"))
    max_value = band.get("maximum", band.get("max"))
    if min_value is None or max_value is None:
        metadata = band.get("metadata", {}).get("", {})
        min_value = metadata.get("STATISTICS_MINIMUM")
        max_value = metadata.get("STATISTICS_MAXIMUM")
    if min_value is None or max_value is None:
        raise RuntimeError(f"Could not read DEM statistics from {path}")
    return float(min_value), float(max_value)


def percentile_from_hist(hist: dict, percentile: float) -> float:
    buckets = hist["buckets"]
    total = sum(float(v) for v in buckets)
    if total <= 0:
        return float(hist["min"])
    target = total * (percentile / 100.0)
    width = (float(hist["max"]) - float(hist["min"])) / float(hist["count"])
    cumulative = 0.0
    for index, value in enumerate(buckets):
        cumulative += float(value)
        if cumulative >= target:
            return float(hist["min"]) + (index + 0.5) * width
    return float(hist["max"])


def rgb_stretches(gdalinfo: str, path: Path, low_pct: float, high_pct: float) -> list[tuple[float, float]]:
    info = gdal_json(gdalinfo, path, "-hist")
    result: list[tuple[float, float]] = []
    for band in info["bands"][:3]:
        hist = band.get("histogram")
        if not hist:
            low = float(band.get("minimum", band.get("min", 0.0)))
            high = float(band.get("maximum", band.get("max", 65535.0)))
        else:
            low = percentile_from_hist(hist, low_pct)
            high = percentile_from_hist(hist, high_pct)
        if high <= low:
            high = low + 1.0
        result.append((low, high))
    return result


def translate_rgb_png(
    gdal_translate: str,
    src: Path,
    dst: Path,
    stretches: list[tuple[float, float]],
    display_max: int,
    exponent: float,
) -> None:
    cmd = [gdal_translate, "-of", "PNG", "-ot", "Byte"]
    for idx, (low, high) in enumerate(stretches, start=1):
        cmd += [f"-scale_{idx}", f"{low:.6f}", f"{high:.6f}", "0", str(display_max)]
    for idx in range(1, 4):
        cmd += [f"-exponent_{idx}", f"{exponent:.6f}"]
    cmd += ["-colorinterp", "red,green,blue", str(src), str(dst)]
    run(cmd)


def crop_raster(
    gdalwarp: str,
    src: Path,
    dst: Path,
    epsg: int,
    xmin: float,
    ymin: float,
    xmax: float,
    ymax: float,
    *,
    xsize: int | None = None,
    ysize: int | None = None,
    out_type: str | None = None,
    resampling: str = "cubic",
    bands: bool = False,
) -> None:
    cmd = [
        gdalwarp,
        "-overwrite",
        "-t_srs",
        f"EPSG:{epsg}",
        "-te",
        str(xmin),
        str(ymin),
        str(xmax),
        str(ymax),
        "-te_srs",
        f"EPSG:{epsg}",
        "-r",
        resampling,
    ]
    if xsize and ysize:
        cmd += ["-ts", str(xsize), str(ysize)]
    if out_type:
        cmd += ["-ot", out_type]
    if bands:
        cmd += ["-co", "INTERLEAVE=PIXEL"]
    cmd += ["-co", "COMPRESS=LZW", "-co", "TILED=YES", str(src), str(dst)]
    run(cmd)


def write_readme(
    path: Path,
    values: dict,
) -> None:
    lines = [
        f"# {values['basename']} UE Terrain Export",
        "",
        "## Source and Target",
        "",
        f"- Center WGS84: lon {values['lon']}, lat {values['lat']}",
        f"- Projected CRS: EPSG:{values['epsg']}",
        f"- Projected center: E {values['center_x']}, N {values['center_y']}",
        f"- Export extent: {values['size_m']} m x {values['size_m']} m",
        f"- Bounds: xmin {values['xmin']}, ymin {values['ymin']}, xmax {values['xmax']}, ymax {values['ymax']}",
        "",
        "## Unreal Import",
        "",
        f"- Heightmap PNG: `{values['height_png']}`",
        f"- Heightmap R16: `{values['height_r16']}`",
        f"- Recommended texture: `{values['recommended_texture']}`",
        f"- Heightmap size: {values['height_size']} x {values['height_size']}",
        f"- Texture size: {values['texture_size']} x {values['texture_size']}",
        f"- X scale: {values['xy_scale']}",
        f"- Y scale: {values['xy_scale']}",
        f"- Z scale: {values['z_scale']}",
        f"- Source elevation min: {values['elev_min']} m",
        f"- Source elevation max: {values['elev_max']} m",
        f"- Source elevation range: {values['elev_range']} m",
        "",
        "If absolute elevation matters, raise the Landscape actor Z by the source minimum elevation in meters.",
        "If only relative relief matters, keep the actor at Z 0.",
        "",
        "## Notes",
        "",
        "- Heightmap filenames intentionally avoid strings like `2017x2017` to prevent Unreal tiled-import misdetection.",
        "- Use the `Darker` texture first when the scene has bright roofs, roads, clouds, or strong UE lighting.",
        "- Enable sRGB on satellite color textures and avoid extra material brightness before judging exposure.",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dem", required=True, help="Source DEM raster, usually GeoTIFF.")
    parser.add_argument("--sat-dir", help="Directory containing Landsat-style B4/B3/B2/B8 TIF files.")
    parser.add_argument("--red", help="Red band raster, e.g. Landsat 8 B4.")
    parser.add_argument("--green", help="Green band raster, e.g. Landsat 8 B3.")
    parser.add_argument("--blue", help="Blue band raster, e.g. Landsat 8 B2.")
    parser.add_argument("--pan", help="Optional panchromatic band, e.g. Landsat 8 B8.")
    parser.add_argument("--image", help="Already-composited RGB satellite raster.")
    parser.add_argument("--center-lon", type=float, required=True)
    parser.add_argument("--center-lat", type=float, required=True)
    parser.add_argument("--size-km", type=float, help="Full square width/height in kilometers.")
    parser.add_argument("--size-m", type=float, help="Full square width/height in meters.")
    parser.add_argument("--radius-km", type=float, help="Radius around center in kilometers; full size is radius*2.")
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--basename")
    parser.add_argument("--target-epsg", type=int)
    parser.add_argument("--height-size", type=int, default=2017, choices=VALID_HEIGHT_SIZES)
    parser.add_argument("--texture-size", type=int, default=4096)
    parser.add_argument("--gdal-bin", help="Directory containing GDAL executables.")
    parser.add_argument("--keep-work", action="store_true", help="Keep temporary cropped bands.")
    parser.add_argument("--no-pansharpen", action="store_true")
    parser.add_argument("--natural-low-pct", type=float, default=1.0)
    parser.add_argument("--natural-high-pct", type=float, default=99.5)
    parser.add_argument("--darker-low-pct", type=float, default=0.5)
    parser.add_argument("--darker-high-pct", type=float, default=99.9)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    dem = Path(args.dem)
    if not dem.exists():
        raise FileNotFoundError(f"DEM not found: {dem}")

    if args.radius_km is not None:
        size_m = args.radius_km * 2000.0
    elif args.size_km is not None:
        size_m = args.size_km * 1000.0
    elif args.size_m is not None:
        size_m = args.size_m
    else:
        raise ValueError("Provide one of --size-km, --size-m, or --radius-km.")
    if size_m <= 0:
        raise ValueError("Area size must be positive.")

    output_dir = Path(args.output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    basename = sanitize_basename(args.basename, output_dir)
    work_dir = output_dir / "_work"
    work_dir.mkdir(exist_ok=True)

    gdal_bin = resolve_gdal_bin(args.gdal_bin)
    gdalinfo = find_exe("gdalinfo.exe", gdal_bin)
    gdalwarp = find_exe("gdalwarp.exe", gdal_bin)
    gdaltranslate = find_exe("gdal_translate.exe", gdal_bin)
    gdalbuildvrt = find_exe("gdalbuildvrt.exe", gdal_bin)
    gdaltransform = find_exe("gdaltransform.exe", gdal_bin)

    epsg = args.target_epsg or utm_epsg(args.center_lon, args.center_lat)
    center_x, center_y = transform_point(gdaltransform, args.center_lon, args.center_lat, epsg)
    half = size_m / 2.0
    xmin, ymin, xmax, ymax = center_x - half, center_y - half, center_x + half, center_y + half

    dem_geo = output_dir / f"{basename}_DEM_EPSG{epsg}_{args.height_size}_float32.tif"
    crop_raster(
        gdalwarp,
        dem,
        dem_geo,
        epsg,
        xmin,
        ymin,
        xmax,
        ymax,
        xsize=args.height_size,
        ysize=args.height_size,
        out_type="Float32",
    )
    elev_min, elev_max = band_stats(gdalinfo, dem_geo)
    elev_range = elev_max - elev_min
    if elev_range <= 0:
        raise RuntimeError("DEM elevation range is zero; cannot create normalized heightmap.")

    height_geotiff = output_dir / f"{basename}_Height_UE_{args.height_size}_uint16_georef.tif"
    height_png = output_dir / f"{basename}_Height_UE_{args.height_size}_uint16.png"
    height_r16 = output_dir / f"{basename}_Height_UE_{args.height_size}_uint16.r16"
    run(
        [
            gdaltranslate,
            "-of",
            "GTiff",
            "-ot",
            "UInt16",
            "-scale",
            str(elev_min),
            str(elev_max),
            "0",
            "65535",
            "-a_nodata",
            "none",
            "-co",
            "COMPRESS=LZW",
            "-co",
            "TILED=YES",
            str(dem_geo),
            str(height_geotiff),
        ]
    )
    run(
        [
            gdaltranslate,
            "-of",
            "PNG",
            "-ot",
            "UInt16",
            "-scale",
            str(elev_min),
            str(elev_max),
            "0",
            "65535",
            "-a_nodata",
            "none",
            str(dem_geo),
            str(height_png),
        ]
    )
    run(
        [
            gdaltranslate,
            "-of",
            "ENVI",
            "-ot",
            "UInt16",
            "-scale",
            str(elev_min),
            str(elev_max),
            "0",
            "65535",
            "-co",
            "INTERLEAVE=BSQ",
            str(dem_geo),
            str(height_r16),
        ]
    )

    red = Path(args.red) if args.red else None
    green = Path(args.green) if args.green else None
    blue = Path(args.blue) if args.blue else None
    pan = Path(args.pan) if args.pan else None
    if args.sat_dir:
        sat_dir = Path(args.sat_dir)
        if not sat_dir.exists():
            raise FileNotFoundError(f"Satellite directory not found: {sat_dir}")
        red = red or find_band(sat_dir, "B4")
        green = green or find_band(sat_dir, "B3")
        blue = blue or find_band(sat_dir, "B2")
        pan = pan or find_band(sat_dir, "B8")

    rgb_source: Path
    separate_bands = False
    if args.image:
        rgb_source = Path(args.image)
        if not rgb_source.exists():
            raise FileNotFoundError(f"Satellite RGB image not found: {rgb_source}")
    else:
        missing = [name for name, path in [("red", red), ("green", green), ("blue", blue)] if not path or not path.exists()]
        if missing:
            raise FileNotFoundError(f"Missing satellite bands: {', '.join(missing)}")
        separate_bands = True
        rgb_source = output_dir / f"{basename}_Satellite_RGB_B432.vrt"
        run([gdalbuildvrt, "-overwrite", "-separate", str(rgb_source), str(red), str(green), str(blue)])

    base_rgb = output_dir / f"{basename}_Satellite_RGB_Base_EPSG{epsg}_{args.texture_size}_uint16.tif"
    crop_raster(
        gdalwarp,
        rgb_source,
        base_rgb,
        epsg,
        xmin,
        ymin,
        xmax,
        ymax,
        xsize=args.texture_size,
        ysize=args.texture_size,
        out_type="UInt16",
        bands=True,
    )
    natural = rgb_stretches(gdalinfo, base_rgb, args.natural_low_pct, args.natural_high_pct)
    darker = rgb_stretches(gdalinfo, base_rgb, args.darker_low_pct, args.darker_high_pct)
    base_natural_png = output_dir / f"{basename}_Satellite_RGB_Base_Natural_{args.texture_size}.png"
    base_darker_png = output_dir / f"{basename}_Satellite_RGB_Base_Darker_{args.texture_size}.png"
    translate_rgb_png(gdaltranslate, base_rgb, base_natural_png, natural, 235, 1.0)
    translate_rgb_png(gdaltranslate, base_rgb, base_darker_png, darker, 225, 1.15)

    recommended_texture = base_darker_png
    if separate_bands and pan and pan.exists() and not args.no_pansharpen:
        py, pan_script, pan_env = qgis_python_env(gdal_bin)
        if py and pan_script and pan_env:
            cropped_pan = work_dir / f"{basename}_B8_crop.tif"
            cropped_red = work_dir / f"{basename}_B4_crop.tif"
            cropped_green = work_dir / f"{basename}_B3_crop.tif"
            cropped_blue = work_dir / f"{basename}_B2_crop.tif"
            for src, dst in [(pan, cropped_pan), (red, cropped_red), (green, cropped_green), (blue, cropped_blue)]:
                crop_raster(gdalwarp, src, dst, epsg, xmin, ymin, xmax, ymax, out_type="UInt16")
            pan_full = work_dir / f"{basename}_pansharpen_crop_uint16.tif"
            run(
                [
                    py,
                    pan_script,
                    "-of",
                    "GTiff",
                    "-co",
                    "COMPRESS=LZW",
                    "-co",
                    "TILED=YES",
                    str(cropped_pan),
                    str(cropped_red),
                    str(cropped_green),
                    str(cropped_blue),
                    str(pan_full),
                ],
                env=pan_env,
            )
            pan_rgb = output_dir / f"{basename}_Satellite_RGB_Pan_EPSG{epsg}_{args.texture_size}_uint16.tif"
            crop_raster(
                gdalwarp,
                pan_full,
                pan_rgb,
                epsg,
                xmin,
                ymin,
                xmax,
                ymax,
                xsize=args.texture_size,
                ysize=args.texture_size,
                out_type="UInt16",
                bands=True,
            )
            pan_natural_png = output_dir / f"{basename}_Satellite_RGB_Pan_Natural_{args.texture_size}.png"
            pan_darker_png = output_dir / f"{basename}_Satellite_RGB_Pan_Darker_{args.texture_size}.png"
            pan_natural = rgb_stretches(gdalinfo, pan_rgb, args.natural_low_pct, args.natural_high_pct)
            pan_darker = rgb_stretches(gdalinfo, pan_rgb, args.darker_low_pct, args.darker_high_pct)
            translate_rgb_png(gdaltranslate, pan_rgb, pan_natural_png, pan_natural, 235, 1.0)
            translate_rgb_png(gdaltranslate, pan_rgb, pan_darker_png, pan_darker, 225, 1.15)
            recommended_texture = pan_darker_png
        else:
            print("WARNING: QGIS Python gdal_pansharpen.py not found; skipped pansharpening.", file=sys.stderr)

    xy_scale = size_m / (args.height_size - 1) * 100.0
    z_scale = elev_range / 512.0 * 100.0
    readme = output_dir / f"{basename}_README_UE_IMPORT.md"
    write_readme(
        readme,
        {
            "basename": basename,
            "lon": args.center_lon,
            "lat": args.center_lat,
            "epsg": epsg,
            "center_x": center_x,
            "center_y": center_y,
            "size_m": size_m,
            "xmin": xmin,
            "ymin": ymin,
            "xmax": xmax,
            "ymax": ymax,
            "height_png": height_png.name,
            "height_r16": height_r16.name,
            "recommended_texture": recommended_texture.name,
            "height_size": args.height_size,
            "texture_size": args.texture_size,
            "xy_scale": xy_scale,
            "z_scale": z_scale,
            "elev_min": elev_min,
            "elev_max": elev_max,
            "elev_range": elev_range,
        },
    )

    if not args.keep_work:
        shutil.rmtree(work_dir, ignore_errors=True)

    print("\nDONE")
    print(f"Output directory: {output_dir}")
    print(f"Heightmap PNG: {height_png}")
    print(f"Heightmap R16: {height_r16}")
    print(f"Recommended texture: {recommended_texture}")
    print(f"README: {readme}")
    print(f"UE X/Y scale: {xy_scale:.6f}")
    print(f"UE Z scale: {z_scale:.6f}")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
