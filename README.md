# Vastlands

Bigger oceans, wider rivers, higher and smoother terrain, world height -64 to 640.

Worldgen mod for Minecraft Java 26.3, for Fabric and NeoForge. The worldgen is pure data
(`common/src/main/resources/data/`); the only code is one small shared mixin
(`common/src/main/java/dev/vastlands/mixin/WorldDimensionsMixin.java`) that keeps Vastlands worlds from being
flagged "experimental" in singleplayer. Both are packaged into each loader jar.

## Requirements
- Fabric: Fabric Loader and Fabric API (for loading the mod's data as a data pack).
- NeoForge: nothing extra (no `@Mod` class; the mixin is registered via `[[mixins]]` in `neoforge.mods.toml`).

## Build
Needs JDK 25 (Gradle toolchain is set to 25).

    ./gradlew build

Output:
- `fabric/build/libs/vastlands-fabric-0.2.0+26.3.jar`
- `neoforge/build/libs/vastlands-neoforge-0.2.0+26.3.jar`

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



