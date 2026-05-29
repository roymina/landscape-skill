# UE Terrain From Geodata

Codex skill for generating Unreal Engine Landscape import assets from real-world DEM and satellite imagery.

The skill takes a geospatial height raster, satellite imagery, a center coordinate, and a display area size, then exports aligned Unreal-ready files:

- 16-bit Landscape heightmap PNG.
- `.r16` raw heightmap fallback.
- Satellite texture PNGs with conservative exposure presets.
- Georeferenced GeoTIFFs for QGIS/GlobalMapper verification.
- A generated Unreal import README with CRS, bounds, elevation range, and scale values.

## Requirements

- Windows is the primary tested environment.
- QGIS with GDAL command line tools installed.
- Python 3.10+.
- Source DEM should be georeferenced, preferably GeoTIFF.
- Satellite imagery should be either:
  - A directory containing Landsat-style `B4`, `B3`, `B2`, and optional `B8` files.
  - Separate red, green, blue, and optional panchromatic band files.
  - One already-composited georeferenced RGB image.

The script auto-detects QGIS/GDAL in common locations such as:

```text
C:\Program Files\QGIS*\bin
C:\OSGeo4W\bin
```

If auto-detection fails, pass `--gdal-bin`.

## Install As A Codex Skill

Clone this repository into your Codex skills directory:

```powershell
git clone git@github.com:roymina/landscape-skill.git `
  "$env:USERPROFILE\.codex\skills\ue-terrain-from-geodata"
```

Restart Codex if the skill list does not refresh automatically.

## Basic Usage

For a Landsat-style folder:

```powershell
python "$env:USERPROFILE\.codex\skills\ue-terrain-from-geodata\scripts\make_ue_terrain.py" `
  --dem "D:\path\ASTGTM2_N30E119_dem.tif" `
  --sat-dir "D:\path\SatelliteMaps" `
  --center-lon 119.84 `
  --center-lat 30.28 `
  --size-km 20 `
  --output-dir "D:\UE_Import\ProjectTerrain" `
  --basename ProjectTerrain
```

For separate RGB bands:

```powershell
python ".\scripts\make_ue_terrain.py" `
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

For one composited satellite RGB GeoTIFF:

```powershell
python ".\scripts\make_ue_terrain.py" `
  --dem "D:\path\dem.tif" `
  --image "D:\path\rgb_satellite.tif" `
  --center-lon 119.84 `
  --center-lat 30.28 `
  --size-km 20 `
  --output-dir "D:\UE_Import\ProjectTerrain"
```

`--size-km` is the full square width/height. For "10 km around the point", use `--size-km 20`.

## Important Options

- `--center-lon`, `--center-lat`: WGS84 decimal degrees.
- `--size-km`: Full square extent in kilometers.
- `--radius-km`: Radius around the center; full extent becomes `radius * 2`.
- `--height-size`: UE Landscape heightmap size. Default is `2017`.
- `--texture-size`: Output satellite texture size. Default is `4096`.
- `--target-epsg`: Override the automatically selected UTM CRS.
- `--no-pansharpen`: Skip panchromatic sharpening even if B8 is available.
- `--gdal-bin`: Explicit GDAL executable directory.

Common valid heightmap sizes:

```text
505, 1009, 2017, 4033, 8129
```

## Outputs

The generated files use safe names that avoid Unreal tiled-heightmap misdetection.

Typical outputs:

- `<basename>_Height_UE_<size>_uint16.png`
- `<basename>_Height_UE_<size>_uint16.r16`
- `<basename>_Height_UE_<size>_uint16_georef.tif`
- `<basename>_DEM_EPSGxxxx_<size>_float32.tif`
- `<basename>_Satellite_RGB_Base_Darker_<textureSize>.png`
- `<basename>_Satellite_RGB_Base_Natural_<textureSize>.png`
- `<basename>_Satellite_RGB_Pan_Darker_<textureSize>.png`
- `<basename>_Satellite_RGB_Pan_Natural_<textureSize>.png`
- `<basename>_README_UE_IMPORT.md`

Use the `Darker` texture first in Unreal if the scene contains bright buildings, roads, or strong lighting.

## Unreal Import Notes

Use the generated README for exact values. The script computes:

- Landscape X/Y scale from real-world extent and heightmap vertex count.
- Landscape Z scale from source DEM elevation range.
- Source minimum elevation if you want absolute terrain height.

Formula reference:

```text
vertex_spacing_m = size_m / (height_size - 1)
xy_scale_cm = vertex_spacing_m * 100
z_scale = elevation_range_m / 512 * 100
```

For material setup:

- Enable `sRGB` on satellite color textures.
- Avoid feeding satellite textures into Emissive unless intentionally self-illuminating.
- Avoid extra brightness multipliers before judging exposure.

## Example Result

For a 20 km area and `2017` heightmap size:

```text
X/Y scale = 20000 / (2017 - 1) * 100 = 992.063492
```

Z scale depends on the DEM elevation range and is written into the generated README.

## Repository Layout

```text
SKILL.md
agents/openai.yaml
references/gdal-unreal-notes.md
scripts/make_ue_terrain.py
```

## License

See `LICENSE`.
