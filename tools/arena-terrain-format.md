# Offline coastline geometry

`arena_terrain_export.py` reads the bundled 1219756 `spaces_*.idx` and `res_packages/*.pkg` archives. Each outdoor `XXXXZZZZo.cdata` is a ZIP archive. The two four-digit hexadecimal fields encode signed X and Z chunk coordinates in a grid of 100-world-unit chunks. The plaintext `space.settings` bounds establish the terrain extent. The playable border can be smaller.

The exporter reads a 33×33 quantized height grid from `terrain2/heights3` on 256-cell maps or `terrain2/heights2` on 128-cell maps. A 36-byte native header precedes the PNG. Decoded RGBA bytes form signed little-endian millimeter heights, with rows advancing along Z. Exported grids use the native 3.125-world-unit spacing. Each sample is stored as a little-endian signed 16-bit integer in tenths of a world unit. Heights below −2 are clamped for the offline shoreline model. The JSON stores this grid as base64-encoded zlib data in `server/data/arena_terrain.json`.

Some spaces have `terrain/enabled=false` in their rendering configuration and still contain above-water height data. The offline server uses those regions for coast collision, height-based line of sight and navigation. The catalog covers all 30 terrain-bearing maps in the Random Battle rotation. Ocean uses the open-water model. Detailed rock model collision, wharves, and overhangs remain outside this heightfield model.

Terrain lookup uses full world names such as `spaces/34_OC_islands`. The runtime API accepts world coordinates `(x, y, z)`. Bounds are `(minX, minZ, maxX, maxZ)`. Pass the map’s playable bounds to `waypoint` to keep routes on the playable side of the map border. `nearest_water` can move a target station off land while keeping it inside a specified circle. Torpedoes and hull centerlines use water at `y=0`. Hull clearance should use the collider’s waterline dimensions. NPC waypoint search can use 8–12 world units to leave room for steering, then retain each leg until the ship approaches it or the objective moves. Radar and hydro can use their own detection path independently of terrain sight.

Regenerate from the project root with `tools\python2-2.7.18\tools\python.exe -B -E -s tools\arena_terrain_export.py`.

## Shell collision on battle and operation maps

Use Python 3 and a local 1219756 client to generate the optional finer height tiles. In the following commands, the client and output folders are relative to the project root.

```powershell
# All 30 battle maps and seven operation maps
python -B tools/arena_shell_heights.py server/client server/data/shell_heights
# Only the seven operation maps
python -B tools/arena_shell_heights.py server/client server/data/shell_heights naval_base naval_defense labyrinth atoll advance s09_LePVE uss_cl
```

Keep generated tiles local. The server loads each map by its resource name, then decodes individual tiles as needed. If a file is missing, shells fall back to the 3.125-unit grid. Visibility, navigation and torpedo collision continue to use the coarse grid.

AI main guns check the predicted arc from each ready mount before firing. Shell dispersion still applies after this check. For a player shell that hits ground, the `ocean shell` entry in `state/port-worker.log` includes the map, shot origin, intended endpoint, contact position, coarse height and native height. A null `nativeY` indicates coarse fallback.
