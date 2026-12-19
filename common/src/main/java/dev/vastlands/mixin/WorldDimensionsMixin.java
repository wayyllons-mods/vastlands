package dev.vastlands.mixin;

import net.minecraft.core.registries.Registries;
import net.minecraft.resources.Identifier;
import net.minecraft.resources.ResourceKey;
import net.minecraft.world.level.biome.MultiNoiseBiomeSource;
import net.minecraft.world.level.biome.MultiNoiseBiomeSourceParameterLists;
import net.minecraft.world.level.dimension.DimensionType;
import net.minecraft.world.level.dimension.LevelStem;
import net.minecraft.world.level.levelgen.WorldDimensions;
import org.spongepowered.asm.mixin.Mixin;
import org.spongepowered.asm.mixin.Unique;
import org.spongepowered.asm.mixin.injection.At;
import org.spongepowered.asm.mixin.injection.Inject;
import org.spongepowered.asm.mixin.injection.callback.CallbackInfoReturnable;

/**
 * Vanilla only counts an overworld as "stable" when its dimension type is minecraft:overworld (or
 * overworld_caves). Vastlands' overworld uses vastlands:overworld (taller build limits), which makes every
 * Vastlands world "experimental" in singleplayer. Treat vastlands:overworld exactly like minecraft:overworld
 * here, with vanilla's biome-source check unchanged; every other source of instability (other dimension
 * types, modified biome parameters, extra/missing dimensions, experimental feature flags) is untouched.
 */
@Mixin(WorldDimensions.class)
public abstract class WorldDimensionsMixin {
    @Unique
    private static final ResourceKey<DimensionType> VASTLANDS$OVERWORLD_TYPE =
            ResourceKey.create(Registries.DIMENSION_TYPE, Identifier.fromNamespaceAndPath("vastlands", "overworld"));

    @Inject(method = "isStableOverworld", at = @At("RETURN"), cancellable = true)
    private static void vastlands$stableOverworldType(LevelStem dimension, CallbackInfoReturnable<Boolean> cir) {
        if (!cir.getReturnValueZ()
                && dimension.type().is(VASTLANDS$OVERWORLD_TYPE)
                && !(dimension.generator().getBiomeSource() instanceof MultiNoiseBiomeSource biomes
                        && !biomes.stable(MultiNoiseBiomeSourceParameterLists.OVERWORLD))) {
            cir.setReturnValue(true);
        }
    }
}
