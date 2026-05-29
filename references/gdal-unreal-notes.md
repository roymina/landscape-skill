# GDAL and Unreal Notes

## UE Landscape Sizes

Use Unreal-supported heightmap sizes. The script defaults to `2017`, a practical size for a 20 km landscape.

Common valid single-heightmap sizes include:

- 505
- 1009
- 2017
- 4033
- 8129

## Scale Math

For a square area:

- Vertex spacing in meters: `size_m / (height_size - 1)`.
- UE X/Y scale in centimeters: `vertex_spacing_m * 100`.
- UE Landscape vertical range at Z scale 100 is 512 meters.
- UE Z scale: `elevation_range_m / 512 * 100`.

If absolute elevation matters, raise the Landscape actor Z by the source minimum elevation in meters. If only relative relief matters, leave the actor at Z 0.

## Tiled Image Trap

UE may treat names containing patterns like `2017x2017` as tiled import metadata. Prefer filenames such as:

- `Project_Height_UE_2017_uint16.png`
- `Project_Height_UE_2017_uint16.r16`

Avoid:

- `Project_Height_2017x2017_uint16.png`
- Tile-like suffixes unless intentionally importing a tiled landscape.

## Satellite Exposure

Raw satellite DN values are not display-ready. Generate multiple conservative display PNGs:

- `Natural`: brighter but preserves highlights.
- `Darker`: safer for white roofs, roads, clouds, and UE lighting.

If the image is still overexposed in UE:

- Try the `Darker` PNG.
- Confirm texture `sRGB` is enabled.
- Remove material brightness multipliers.
- Avoid feeding the texture into Emissive.
- Regenerate with a lower `--display-max` or a higher high-percentile value.

## Landsat RGB Mapping

For Landsat 8 true color:

- B4 = Red
- B3 = Green
- B2 = Blue
- B8 = Panchromatic, optional for pansharpening

Pansharpening can improve perceived sharpness but may amplify noise or edge artifacts. Keep both base and pansharpened outputs.
