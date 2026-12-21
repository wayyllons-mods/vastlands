# Vastlands

Bigger oceans, wider rivers, higher and smoother terrain, world height -64 to 640, upland lakes and ponds,
sea cliffs, fjords and river deltas, desert dunes, and underground rivers.

Worldgen mod for Minecraft Java 26.3 and 26.4, for Fabric and NeoForge. The worldgen is pure data
(`versions/<mc>/resources/data/`, generated per Minecraft version by `tools/build_data.py`); the only code is one
small shared mixin (`common/src/main/java/dev/vastlands/mixin/WorldDimensionsMixin.java`) that keeps Vastlands
worlds from being flagged "experimental" in singleplayer. Both are packaged into each loader jar.

## Which jar to use
Each jar only loads on its own Minecraft version (the loaders refuse the others).

| Minecraft | Fabric | NeoForge |
|---|---|---|
| 26.3 | `vastlands-fabric-0.4.0+26.3.jar` | `vastlands-neoforge-0.4.0+26.3.jar` |
| 26.4, 26.4.1 | `vastlands-fabric-0.4.0+26.4.jar` | `vastlands-neoforge-0.4.0+26.4.jar` |

The terrain is the same on both versions. 26.4's new ice caves also generate in Vastlands worlds, at about vanilla
depth (see DESIGN.md for details).

New in 0.4.0:
- Everything horizontal is 20% smaller (0.8x): continents, oceans, mountain ranges, valleys and rivers, climate and
  biome zones, lakes, ponds, dunes, cliffs, fjords, deltas and underground rivers. Heights are unchanged. One knob:
  `hscale` in `tools/build_data.py`.
- Smoother terrain to compensate: mean land slope about 9% above vanilla (hills and valley sides slightly gentler, 3D
  noise roughness reduced; plateaus ~Y140-150, highest peaks ~Y480-560).
- More lakes and ponds per area (same rules, closer spacing): about 1.1 lakes per km2 of land above Y100 and ~16
  ponds per km2 of land above Y70.
- Lakes and ponds no longer leak their water level onto downhill slopes next to the bank (wider embankment).
- Existing 0.3.0 worlds: newly generated chunks use the new scale, so there will be seams at the border of explored
  terrain. Start a new world for 0.4.0.

New in 0.3.0:
- Upland lakes (0.3.0 numbers; see 0.4.0 above): about 0.7-0.8 lakes per km2 of land above Y100 (lake levels Y90-470), mostly 40-190 blocks across,
  with flat water in real hollows and banks; frozen in cold biomes. Most of them use the river / frozen river biome.
- Small ponds: about 10 per km2 of land above Y70 (16 on plateaus, 8-9 on hills, 7-8 in mountains, ~5 as desert
  oases), 12-28 blocks across, 2-5 deep, one flat water level, in the surrounding land biome.
- Coastal variety: sea cliffs (about a quarter of the coastline, 24-78 blocks high), fjords on cold coasts (deep
  U-shaped channels up to ~4 km inland), and river deltas with flats, lagoons and sand bars.
- Desert dunes: wind-aligned transverse dunes, 6-20 blocks high, in deserts.
- Underground rivers at about sea level under the uplands (water-filled winding tunnels), and rare lava tunnels near
  the bottom of the world.
- 26.4 ice caves moved up to about vanilla depth (no longer reaching bedrock or the lava level).
- Existing Vastlands worlds: only newly generated chunks get the new features, so lakes, cliffs or dunes can be cut
  off at the border of already-generated terrain.

## Requirements
- Fabric: Fabric Loader 0.19+ and Fabric API (for loading the mod's data as a data pack).
  Tested with Loader 0.20.1, Fabric API 0.170.0+26.3 / 0.169.4+26.4 / 0.170.0+26.4.1.
- NeoForge: nothing extra (no `@Mod` class; the mixin is registered via `[[mixins]]` in `neoforge.mods.toml`).
  Tested with NeoForge 26.3.0.119, 26.4.0.34-beta and 26.4.1.4-beta.

## Build
Needs JDK 25 (Gradle toolchain is set to 25). One build produces all four jars:

    ./gradlew build

Output:
- `fabric/26.3/build/libs/vastlands-fabric-0.4.0+26.3.jar`
- `neoforge/26.3/build/libs/vastlands-neoforge-0.4.0+26.3.jar`
- `fabric/26.4/build/libs/vastlands-fabric-0.4.0+26.4.jar`
- `neoforge/26.4/build/libs/vastlands-neoforge-0.4.0+26.4.jar`

Layout: each `(loader, Minecraft version)` pair is a Gradle subproject (`:fabric-26.4`, ...) in `<loader>/<mc>/`.
They all use the shared `fabric/build.gradle` or `neoforge/build.gradle`. Version-specific inputs are in `versions/<mc>/`:
`version.properties` (Minecraft, loader and Fabric API versions, metadata ranges) and `resources/` (generated
worldgen data, lang and `pack.mcmeta`). To add a Minecraft version, dump its vanilla data, add an entry to
`MC_VERSIONS` in `tools/build_data.py`, run `python3 -I tools/build_data.py --mc <mc>`, and add
`versions/<mc>/version.properties`.

## Cool Seeds
-# Some cool seeds when using the mod.

Elevated Savanna, Jungle, & Plains, with nearby ocean.
-1589742820976283960

Elevated plains, Acacia, Birch & Oak forests, right on the ocean.
921084619942216228

Large hilled plains, forest, near water, with large rivers.
16085872231271792

Large, gently sloped elevated plains with nearby ocean, with nearby poplar forest, swamp, old growth birch, oak forest.
-2061709377585553461

Elevated Ice Spikes, Snowplains, & Taiga.
4284062631164431294

Elevated Bad Lands w/ badlands forests, Large sloped jungle
4032725538215315510

License: MIT



