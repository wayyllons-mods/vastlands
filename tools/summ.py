import json,sys
for f in sys.argv[1:]:
    s=json.load(open(f+'/stats.json'))
    lm=s.get('land_masses_incl_rivers',s['land_masses']); ob=s['ocean_basins']; bf=s['biome_fragmentation']['land_biomes']; lh=s['land_height']; of=s['ocean_floor']
    print(f.split('/')[-1], f"oceanBiome={s['ocean_biome_water_fraction']:.3f} water={s['ocean_fraction']:.3f} land p50/p90/p99/max={lh['p50']}/{lh['p90']}/{lh['p99']}/{lh['max']} floor p50={of['p50']} p10={of['p10']} slope={s['land_mean_abs_slope']:.3f}",
      f"river={s['river']['median_width']}/{s['river'].get('water_channel_median_width')} | LM largest%={lm['largest_share_of_class']*100:.0f} ge50={lm.get('count_ge_50km2')} isl={lm.get('count_0p5_to_10km2')} top5km2={[round(a/1e6) for a in lm['top5_areas']]}",
      f"| ocean largest%={ob['largest_share_of_class']*100:.0f} basins={ob['count']} medge1={ob['median_area_of_ge_1km2']/1e6:.1f} | tiny={bf['tiny_per_km2']:.2f} med={bf['median_area']}")
