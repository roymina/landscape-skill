---
name: ue-terrain-from-geodata
description: Generate Unreal Engine-ready terrain assets from geospatial DEM and satellite imagery. Use when the user provides a height/DEM GeoTIFF or raster, satellite imagery or separated bands, a center longitude/latitude, and an area size, and wants aligned UE Landscape heightmaps, .r16 files, satellite texture PNGs, and import scale parameters for real-world terrain reconstruction.
---

# UE Terrain From Geodata

## Overview

Use this skill to produce aligned Unreal Engine Landscape import assets from geospatial rasters:

- 16-bit UE heightmap PNG with safe non-tiled filename.
- Optional `.r16` raw heightmap.
- Georeferenced DEM and imagery GeoTIFFs for QGIS/GlobalMapper verification.
- Satellite texture PNGs with conservative exposure presets.
- A README containing CRS, bounds, elevation range, and UE import scale values.

Prefer the bundled script for repeatability. Do not hand-edit rasters in QGIS unless the script is missing a needed capability.

## Required Inputs

Collect these before running the script:

- DEM path, usually GeoTIFF.
- Satellite imagery path, band paths, or directory containing Landsat-style bands.
- Center coordinate as WGS84 longitude and latitude.
- Display area size as full width/height in kilometers or meters.
- Output directory.

Ask only for missing critical values. If the user gives DMS coordinates, convert them to decimal degrees before running the script.

## Quick Command

For a Landsat-style folder containing `B4`, `B3`, `B2`, and optionally `B8`:

```powershell
python C:\Users\jnmcl\.codex\skills\ue-terrain-from-geodata\scripts\make_ue_terrain.py `
  --dem "D:\path\ASTGTM2_N30E119_dem.tif" `
  --sat-dir "D:\path\SatelliteMaps" `
  --center-lon 119.84 `
  --center-lat 30.28 `
  --size-km 20 `
  --output-dir "D:\UE_Import\ProjectTerrain" `
  --basename ProjectTerrain
```

For separate RGB band files:

```powershell
python C:\Users\jnmcl\.codex\skills\ue-terrain-from-geodata\scripts\make_ue_terrain.py `
  --dem "D:\path\dem.tif" `
  --red "D:\path\B4.TIF" `
  --green "D:\path\B3.TIF" `
  --blue "D:\path\B2.TIF" `
  --pan "D:\path\B8.TIF" `
  --center-lon 119.84 `
  --center-lat 30.28 `
  --size-km 20 `
  --output-dir "D:\UE_Import\ProjectTerrain"
```

For one already-composited satellite RGB raster:

```powershell
python C:\Users\jnmcl\.codex\skills\ue-terrain-from-geodata\scripts\make_ue_terrain.py `
  --dem "D:\path\dem.tif" `
  --image "D:\path\rgb_satellite.tif" `
  --center-lon 119.84 `
  --center-lat 30.28 `
  --size-km 20 `
  --output-dir "D:\UE_Import\ProjectTerrain"
```

## Workflow

1. Run the script with the user's source DEM, imagery, center, and area size.
2. Prefer a short ASCII output path such as `D:\UE_Import\<name>` for files that UE will import.
3. Inspect the generated README and report:
   - Heightmap path.
   - Recommended satellite texture path.
   - X/Y/Z scale values.
   - CRS, center, and extent.
4. If UE reports a tiled image prompt, ensure the heightmap filename does not contain dimension strings like `2017x2017` or tile-like suffixes. The script already avoids this.
5. If the satellite texture looks overexposed, tell the user to try the generated `Darker` PNG first, then regenerate with `--color-presets darker` or lower `--display-max`.

## Output Selection

Use these outputs by default:

- Heightmap: `<basename>_Height_UE_<heightSize>_uint16.png`
- Fallback heightmap: `<basename>_Height_UE_<heightSize>_uint16.r16`
- Satellite texture: `<basename>_Satellite_RGB_Pan_Darker_<textureSize>.png` when available.
- If pansharpening looks noisy, use `<basename>_Satellite_RGB_Base_Darker_<textureSize>.png`.
- For GIS verification, use the `*_EPSG*.tif` files.

## Unreal Import Rules

- Use the generated heightmap PNG or `.r16` for Landscape import.
- Use the README's X/Y/Z scale values.
- Enable `sRGB` on satellite color textures.
- Do not route the satellite texture to Emissive unless the material intentionally self-illuminates.
- Avoid extra brightness multiplication in the material before judging exposure.

## Notes

- The script auto-detects QGIS/GDAL in common Windows install paths.
- The script auto-selects UTM EPSG from the center coordinate unless `--target-epsg` is supplied.
- The `--size-km` value means full square width, not radius. For "10 km around the point" use `--size-km 20` unless the user explicitly means 10 km total width.
- See `references/gdal-unreal-notes.md` when diagnosing GDAL, exposure, CRS, or UE import issues.
