# Vastlands

Bigger oceans, wider rivers, higher and smoother terrain, world height -64 to 640.

Data-only worldgen mod (no Java code) for Minecraft Java 26.3, for Fabric and NeoForge.
The worldgen JSON lives in `common/src/main/resources/data/vastlands/` and is packaged into both loader jars.

## Requirements
- Fabric: Fabric Loader and Fabric API (for loading the mod's data as a data pack).
- NeoForge: nothing extra (uses the code-free `lowcodefml` loader).

## Build
Needs JDK 25 (Gradle toolchain is set to 25).

    ./gradlew build

Output:
- `fabric/build/libs/vastlands-fabric-0.1.0+26.3.jar`
- `neoforge/build/libs/vastlands-neoforge-0.1.0+26.3.jar`

License: MIT
