"""Hand-written layer over the game data: what each spell is for (tags) and which value is which effect.

Format, one ability per line (blank lines and # comments ignored):

    name | tags | effects | extras

  name     full internal name, or "~x" = the current "@prefix" + "_x".
  tags     judgment tags (the generator adds the mechanical ones: stun/root/slow/... from effects, aoe, channel,
           dot, global). Vocabulary (INTERFACES.md 6 + harass/dispel/push):
             nuke escape gapclose save heal buff debuff summon farm wave vision init steroid harass dispel push
  effects  type=src ...   type is a key of the engine's `effect` table (stun root slow slowPct silence hex disarm
           fear taunt sleep knockback pull heal shield invis blink haste immune invuln dispelSelf dispelEnemy
           summon illusion vision armor break_ cyclone banish leash mute blind ethereal).
           src: an AbilityValues key, "@cast_range" "@duration" "@channel" "@damage", a number, or "true".
  extras   key=value ...: radius= width= speed= dmg= dps= dur= max= (AbilityValues keys or numbers),
           travel=instant|tracking|linear|delay|attack, delay=, team=enemy|ally|both|self, pierce=y|n,
           note=free_text_with_underscores, unsure=1 (marks the line as a guess in the report).

Every key named here is checked against the game data by the tests (a typo fails the build).
"""

CURATED = r"""
@antimage
~blink | escape gapclose init | blink=@cast_range |
~counterspell | save | immune=duration | team=self note=spell_reflect_and_magic_resist
~counterspell_ally | save | immune=duration | team=ally
~mana_void | nuke | stun=mana_void_ministun | radius=mana_void_aoe_radius note=damage_per_missing_mana_x_mana_void_damage_per_mana
~mana_overload | summon escape | illusion=duration |

@axe
~berserkers_call | init | taunt=duration | radius=radius
~battle_hunger | harass debuff | slow=duration slowPct=slow | dps=damage_per_second
~culling_blade | nuke | | dmg=damage note=execute_threshold_is_damage

@bane
~enfeeble | debuff harass | | dur=duration
~brain_sap | nuke heal harass | heal=brain_sap_damage | dmg=brain_sap_damage
~fiends_grip | init | stun=@channel | dps=fiend_grip_damage note=channel_damage_per_tick_0.5s
~nightmare | save | sleep=@duration | note=can_target_ally_to_save

@bloodseeker
~bloodrage | buff steroid | | team=both
~blood_bath | nuke wave farm | silence=silence_duration | radius=radius dmg=damage travel=delay delay=2.6 unsure=1 note=delay_from_older_patches
~rupture | debuff gapclose | | dur=duration note=damage_from_movement
~blood_mist | nuke | slow=0.5 slowPct=movement_slow | radius=radius unsure=1

@crystal_maiden
~crystal_nova | nuke harass wave | slow=duration slowPct=movespeed_slow vision=vision_duration | radius=radius dmg=nova_damage
~frostbite | nuke | root=duration | dps=damage_per_second
~freezing_field | nuke | slow=slow_duration slowPct=movespeed_slow | radius=radius dmg=damage
~crystal_clone | escape | |
~let_it_go | debuff | slow=0.5 slowPct=slow | radius=path_radius unsure=1

@drow_ranger
~frost_arrows | harass | slow=1.5 | travel=attack unsure=1 note=slow_duration_from_older_patches
~multishot | nuke farm wave | | width=arrow_width
~wave_of_silence | save escape | silence=silence_duration knockback=knockback_duration | width=wave_width
~glacier | buff | |

@earthshaker
~fissure | init nuke escape | stun=stun_duration | radius=fissure_radius dmg=fissure_damage travel=instant
~enchant_totem | buff steroid | |
~aftershock | | stun=@duration | radius=aftershock_range dmg=aftershock_damage
~echo_slam | nuke init | | radius=echo_slam_echo_range dmg=echo_slam_initial_damage

@juggernaut
~blade_fury | escape farm wave nuke | immune=duration | radius=blade_fury_radius dps=blade_fury_damage
~healing_ward | heal save | heal=healing_ward_heal_amount | radius=healing_ward_aura_radius note=heal_is_pct_max_hp_per_second
~omni_slash | nuke | invuln=duration | radius=omni_slash_radius
~swift_slash | nuke | invuln=duration |

@mirana
~arrow | init nuke | stun=arrow_max_stun vision=arrow_vision | width=arrow_width speed=arrow_speed travel=linear dmg=@damage note=stun_scales_with_distance_up_to_arrow_max_stunrange
~invis | save escape init | invis=duration | team=ally
~leap | escape gapclose buff | blink=leap_distance |
~starfall | nuke wave farm harass | | radius=starfall_radius dmg=damage

@nevermore
~shadowraze1 | nuke farm wave harass | | radius=shadowraze_radius dmg=shadowraze_damage
~shadowraze2 | nuke farm wave harass | | radius=shadowraze_radius dmg=shadowraze_damage
~shadowraze3 | nuke farm wave harass | | radius=shadowraze_radius dmg=shadowraze_damage
~frenzy | buff steroid | |
~requiem | nuke init | fear=requiem_fear_duration slow=requiem_slow_duration slowPct=requiem_reduction_ms | radius=requiem_radius dmg=@damage note=damage_per_soul_line

@morphling
~waveform | escape gapclose nuke | | width=width
~adaptive_strike_agi | nuke | stun=stun_max | dmg=damage_base travel=tracking note=stun_and_damage_scale_with_str_agi
~morph_agi | buff | |
~morph_str | save buff | |
~replicate | escape | illusion=duration |
~morph_replicate | escape | |

@phantom_lancer
~spirit_lance | nuke harass | slow=duration | dmg=lance_damage travel=tracking
~doppelwalk | escape | illusion=illusion_duration | radius=target_aoe
~phantom_edge | gapclose | |

@puck
~illusory_orb | nuke harass wave escape | | radius=radius dmg=damage travel=linear
~ethereal_jaunt | escape | |
~waning_rift | nuke escape | silence=silence_duration blink=max_distance | radius=radius dmg=damage
~phase_shift | escape save | invuln=duration | note=dodges_projectiles
~dream_coil | init | stun=coil_stun_duration leash=coil_duration | radius=coil_radius dmg=coil_initial_damage note=stun_on_break_or_landing

@pudge
~flesh_heap | buff save | | team=self
~meat_hook | init nuke | pull=true | width=hook_width speed=hook_speed travel=linear dmg=damage pierce=y
~rot | nuke farm | slowPct=rot_slow | radius=rot_radius dps=rot_damage
~dismember | nuke | stun=@channel | dps=dismember_damage

@razor
~plasma_field | nuke wave farm harass | slow=slow_duration slowPct=slow_max | radius=radius dmg=damage_max
~static_link | debuff harass | | dur=drain_duration
~eye_of_the_storm | nuke | | radius=radius dmg=damage

@sandking
sandking_burrowstrike | init nuke escape | stun=burrow_duration blink=@cast_range | width=burrow_width speed=burrow_speed dmg=@damage travel=linear
sandking_sand_storm | farm wave escape nuke | invis=@duration | radius=sand_storm_radius dps=sand_storm_damage note=dps_is_per_0.2_tick_x5
sandking_epicenter | nuke init | slowPct=epicenter_slow | radius=epicenter_radius_base dmg=epicenter_damage note=channel_then_pulses
sandking_scorpion_strike | nuke harass farm | slow=debuff_duration | radius=radius dmg=attack_damage unsure=1

@storm_spirit
~static_remnant | nuke harass farm wave | | radius=static_remnant_damage_radius dmg=static_remnant_damage
~electric_vortex | init | pull=@duration | note=target_cannot_act_while_pulled
~ball_lightning | escape gapclose init | | radius=ball_lightning_aoe note=mana_per_distance

@sven
~storm_bolt | init nuke | stun=bolt_stun_duration | radius=bolt_aoe dmg=@damage travel=tracking
~warcry | buff save | | radius=radius team=ally
~gods_strength | buff steroid | |

@tiny
~avalanche | nuke init wave | stun=total_duration | radius=radius dmg=avalanche_damage
~toss | nuke init save | stun=duration | radius=radius dmg=toss_damage note=can_toss_ally_out
~tree_grab | buff steroid | |
~toss_tree | nuke harass | | radius=splash_radius
~tree_channel | nuke wave | | radius=splash_radius

@vengefulspirit
~magic_missile | nuke | stun=magic_missile_stun | dmg=magic_missile_damage travel=tracking
~wave_of_terror | debuff harass vision | vision=vision_duration | width=wave_width dmg=damage travel=linear
~nether_swap | save init | | dmg=damage note=swap_positions_ally_or_enemy

@windrunner
~shackleshot | init | stun=stun_duration | speed=arrow_speed travel=tracking note=needs_tree_or_unit_behind
~powershot | nuke wave farm | slow=slow_duration slowPct=slow | width=arrow_width dmg=powershot_damage travel=linear
~windrun | escape gapclose buff | |
~focusfire | buff steroid | |
~gale_force | debuff | knockback=duration | radius=radius

@zuus
~heavenly_jump | escape nuke | slow=duration slowPct=move_slow blink=hop_distance | radius=range dmg=damage
~arc_lightning | nuke farm wave harass | | radius=radius dmg=arc_damage
~lightning_bolt | nuke vision | stun=ministun_duration vision=sight_duration | radius=spread_aoe dmg=damage
~cloud | nuke | | radius=cloud_radius
~thundergods_wrath | nuke vision | vision=sight_duration | dmg=damage note=global

@kunkka
~torrent | init nuke | stun=stun_duration slow=slow_duration | radius=radius dmg=torrent_damage travel=delay delay=1.6 unsure=1 note=delay_from_older_patches
~tidebringer | farm wave harass | | travel=attack
~x_marks_the_spot | save debuff | | dur=duration note=returns_target_after_duration
~ghostship | init nuke save | stun=stun_duration | radius=ghostship_width dmg=@damage travel=delay delay=tooltip_delay
~tidal_wave | debuff | knockback=duration | radius=radius dmg=damage

@lina
~dragon_slave | nuke farm wave harass | | width=dragon_slave_width_end dmg=dragon_slave_damage travel=linear
~light_strike_array | nuke | stun=light_strike_array_stun_duration | radius=light_strike_array_aoe dmg=light_strike_array_damage travel=delay delay=0.5 unsure=1
~flame_cloak | buff escape | | dur=flame_cloak_duration
~laguna_blade | nuke | | dmg=damage travel=delay delay=damage_delay

@lich
~frost_nova | nuke harass | slow=4 slowPct=slow_movement_speed | radius=radius dmg=damage unsure=1 note=slow_duration_from_older_patches
~frost_shield | save buff | slowPct=movement_slow | radius=radius dur=duration team=ally
~sinister_gaze | init | stun=channel_duration pull=channel_duration | note=hypnotized_target_walks_to_lich
~chain_frost | nuke | slow=slow_duration slowPct=slow_movement_speed | dmg=damage travel=tracking
~ice_spire | debuff | | radius=aura_radius

@lion
~impale | init nuke | stun=duration | width=width speed=speed dmg=damage travel=linear
~voodoo | debuff | hex=duration |
~mana_drain | debuff | slow=@channel | note=channel_mana_drain
~finger_of_death | nuke | | dmg=damage travel=delay delay=damage_delay

@shadow_shaman
~ether_shock | nuke wave farm harass | | radius=end_radius dmg=damage
~voodoo | debuff | hex=duration |
~shackles | init nuke | stun=@channel | dmg=total_damage
~mass_serpent_ward | push nuke summon | summon=duration |
~urnaconda | nuke summon | | radius=impact_radius dmg=impact_damage speed=speed unsure=1

@slardar
~sprint | escape gapclose buff | | dur=duration
~slithereen_crush | init nuke | stun=stun_duration slow=crush_extra_slow_duration slowPct=crush_extra_slow | radius=crush_radius dmg=crush_damage
~amplify_damage | debuff vision | armor=armor_reduction | dur=duration

@tidehunter
~gush | nuke harass debuff | | dmg=gush_damage travel=tracking
~kraken_shell | dispel save | dispelSelf=true | team=self
~anchor_smash | nuke farm harass debuff | | dmg=attack_damage
~ravage | init nuke | stun=duration | radius=radius dmg=@damage speed=speed
~dead_in_the_water | debuff | leash=duration | unsure=1

@witch_doctor
~paralyzing_cask | nuke | stun=hero_duration | dmg=base_damage travel=tracking
~voodoo_restoration | heal | heal=heal | radius=radius team=ally
~maledict | nuke | | radius=radius
~death_ward | nuke | | dur=@channel
~voodoo_switcheroo | save escape | | team=self

@riki
~smoke_screen | debuff escape | silence=@duration | radius=radius
~blink_strike | gapclose escape nuke | | dmg=bonus_damage
~tricks_of_the_trade | nuke escape | invuln=@channel | radius=radius
~poison_dart | nuke | sleep=duration slow=debuff_duration slowPct=movement_slow | dmg=damage

@enigma
~malefice | nuke | stun=stun_duration | dmg=damage note=stun_instances_times_stun_duration
~demonic_conversion | summon farm push | |
~midnight_pulse | nuke | | radius=radius dur=duration
~black_hole | init nuke | stun=@channel pull=@channel | radius=radius dmg=damage

@tinker
~laser | nuke | blind=duration | dmg=laser_damage
~march_of_the_machines | wave farm nuke push | | radius=radius dmg=damage
~keen_teleport | escape push | | note=channel_teleport_to_point
~rearm | buff | | note=refresh_cooldowns_channel
~warp_grenade | debuff save | slow=debuff_duration slowPct=movement_slow_pct | dmg=damage
~defense_matrix | save buff | shield=damage_absorb | team=ally
~heat_seeking_missile | nuke | | radius=radius dmg=damage
~deploy_turrets | nuke wave | | radius=drop_aoe_radius unsure=1

@sniper
~concussive_grenade | escape debuff nuke | slow=debuff_duration slowPct=slow knockback=knockback_duration | radius=radius dmg=damage
~shrapnel | nuke harass wave farm | slow=slow_duration slowPct=slow_movement_speed | radius=radius dps=shrapnel_damage travel=delay delay=damage_delay
~take_aim | buff steroid | |
~assassinate | nuke | | dmg=damage travel=tracking

@necrolyte
~death_pulse | nuke heal wave farm harass | heal=heal | team=both
~ghost_shroud | save escape heal | ethereal=duration | radius=slow_aoe team=self
~reapers_scythe | nuke | stun=stun_duration | note=damage_per_missing_hp
~death_seeker | nuke heal escape | ethereal=ethereal_duration |

@warlock
~fatal_bonds | debuff | | radius=search_aoe dur=duration
~shadow_word | heal nuke harass | heal=damage | dps=damage team=both
~upheaval | debuff | slow=duration slowPct=max_slow | radius=aoe dps=damage_per_second
~rain_of_chaos | init summon | stun=stun_duration summon=golem_duration | radius=aoe travel=delay delay=stun_delay

@beastmaster
~wild_axes | nuke farm wave harass debuff | | radius=radius dmg=axe_damage
~summon_razorback | summon push | summon=duration |
~summon_thunderhide | summon push | |
~summon_raptor | summon vision | summon=duration |
~primal_roar | init nuke | stun=duration slowPct=slow_movement_speed_pct | dmg=damage

@queenofpain
~shadow_strike | nuke harass debuff | slowPct=movement_slow | dmg=strike_damage dps=duration_damage dur=duration travel=tracking
~blink | escape gapclose init | blink=@cast_range |
~scream_of_pain | nuke wave farm harass | | dmg=damage note=radius_from_ability_cast_range
~sonic_wave | nuke | knockback=knockback_duration | radius=final_aoe dmg=damage travel=linear pierce=y

@venomancer
~venomous_gale | nuke harass debuff | slow=duration slowPct=movement_slow | radius=radius dmg=strike_damage travel=linear
~plague_ward | summon push harass | summon=duration |
~noxious_plague | nuke debuff | slow=debuff_duration slowPct=movement_slow | radius=debuff_radius dmg=impact_damage travel=tracking
~snakebite | nuke harass | | dmg=base_damage dps=tick_damage unsure=1

@faceless_void
~time_walk | escape gapclose init save | blink=range | note=backtracks_damage_taken
~time_walk_reverse | escape | |
~time_dilation | debuff | slow=duration slowPct=slow | radius=radius
~chronosphere | init | stun=duration | radius=radius note=freezes_everything_inside_except_void

@skeleton_king
~hellfire_blast | nuke | stun=blast_stun_duration slow=blast_dot_duration slowPct=blast_slow | dmg=damage travel=tracking
~bone_guard | summon push farm | summon=skeleton_duration |
~reincarnation | save | slow=slow_duration slowPct=movespeed | radius=slow_radius

@death_prophet
~carrion_swarm | nuke wave farm harass | | width=end_radius dmg=damage travel=linear
~silence | debuff | silence=@duration | radius=radius speed=projectile_speed
~spirit_siphon | heal debuff harass | | dps=damage dur=haunt_duration
~exorcism | push nuke buff | | radius=radius

@phantom_assassin
~stifling_dagger | nuke harass farm | slow=duration slowPct=move_slow | dmg=base_damage travel=tracking note=plus_pct_attack_damage
~phantom_strike | gapclose escape init | blink=@cast_range | team=both
~blur | escape | |
~fan_of_knives | nuke | | radius=radius

@pugna
~nether_blast | nuke push wave harass | | radius=radius dmg=blast_damage travel=delay delay=0.9 unsure=1
~decrepify | save debuff | ethereal=@duration | team=both note=ally_saves_from_physical_enemy_amplifies_magic
~nether_ward | debuff | | radius=radius
~life_drain | heal nuke | | dur=@duration team=both

@templar_assassin
~refraction | buff save steroid | | dmg=bonus_damage
~meld | nuke buff escape | invis=true | dmg=bonus_damage
~psionic_trap | debuff vision | | radius=trap_radius
~trap | debuff | |

@viper
~poison_attack | harass debuff | slow=duration | dps=damage travel=attack
~nethertoxin | debuff harass | break_=duration | radius=radius
~viper_strike | nuke debuff | slow=duration | dps=damage travel=tracking
~nose_dive | nuke | | radius=corrosive_radius

@luna
~lucent_beam | nuke harass | stun=stun_duration | dmg=beam_damage
~lunar_orbit | nuke farm buff | | radius=rotating_glaives_hit_radius unsure=1
~eclipse | nuke | | radius=radius

@dragon_knight
~breathe_fire | nuke wave farm harass debuff | | width=end_radius dmg=damage travel=linear
~dragon_tail | nuke | stun=stun_duration | dmg=damage
~elder_dragon_form | buff steroid push farm | | dur=duration
~fireball | nuke | | radius=radius dps=damage

@dazzle
~poison_touch | nuke harass | slow=duration slowPct=slow | width=end_radius dps=damage
~shallow_grave | save | | team=ally dur=duration
~shadow_wave | heal nuke wave | heal=damage | radius=damage_radius dmg=damage team=ally
~nothl_projection | escape save | | unsure=1
~through_the_realm | buff | | unsure=1

@rattletrap
~battery_assault | nuke harass | stun=0.1 | radius=radius dmg=damage unsure=1 note=ministun_per_shrapnel
~power_cogs | init debuff | | radius=cogs_radius dmg=damage
~rocket_flare | nuke vision harass | vision=duration slow=slow_duration slowPct=slow_pct | radius=radius dmg=damage
~hookshot | init gapclose | stun=duration | radius=stun_radius dmg=damage travel=linear
~overclocking | buff | |
~jetpack | escape | |

@leshrac
~split_earth | nuke init | stun=duration | radius=radius dmg=@damage travel=delay delay=0.35 unsure=1
~diabolic_edict | push nuke | | radius=radius
~lightning_storm | nuke harass farm | slow=slow_duration slowPct=movespeed_slow | radius=radius dmg=damage
~pulse_nova | nuke wave farm | | radius=radius dmg=damage
~greater_lightning_storm | nuke | | radius=radius

@furion
~sprout | debuff vision | root=duration vision=duration | radius=sprout_damage_radius dmg=sprout_damage note=trees_trap_target
~teleportation | escape push | | note=global_teleport
~force_of_nature | summon push farm | summon=treant_duration |
~wrath_of_nature | nuke farm | | dmg=damage note=global_bounce

@life_stealer
~rage | save buff | immune=duration | team=self
~open_wounds | debuff heal | slow=duration | dur=duration
~infest | escape save init | | radius=radius dmg=damage team=both
~consume | nuke | |

@dark_seer
~vacuum | init nuke | pull=duration | radius=radius dmg=damage
~ion_shell | nuke farm wave harass buff | | radius=radius dps=damage_per_second dur=duration team=both
~surge | buff gapclose escape save | haste=duration | team=ally
~wall_of_replica | init debuff | illusion=duration | width=width

@clinkz
~strafe | buff steroid | | dur=duration
~burning_barrage | nuke farm wave | | width=projectile_width
~searing_arrows | harass | | dmg=damage_bonus travel=attack
~wind_walk | escape gapclose | invis=duration |
~burning_army | summon nuke push | |
~death_pact | buff heal | | dur=duration

@omniknight
~hammer_of_purity | nuke harass | slow=duration slowPct=movement_slow | dmg=base_damage travel=attack
~purification | heal nuke save | heal=heal | radius=radius dmg=heal team=ally
~martyr | save buff | | dur=duration team=ally note=named_Repel_in_game_magic_resist_regen
~guardian_angel | save | immune=duration | radius=radius team=ally note=physical_immunity

@enchantress
~little_friends | debuff | root=root_base_duration | radius=radius unsure=1
~enchant | debuff farm | slow=slow_duration slowPct=slow_movement_speed summon=dominate_duration | note=charms_creep_or_slows_hero
~natures_attendants | heal | heal=heal | radius=radius team=self
~impetus | nuke harass | | travel=attack
~bunny_hop | escape | blink=hop_distance |

@huskar
~inner_fire | escape nuke | disarm=disarm_duration knockback=knockback_duration | radius=radius dmg=damage
~burning_spear | harass nuke | | dps=burn_damage travel=attack
~life_break | init gapclose nuke | slow=slow_duration_tooltip | note=damage_is_pct_target_hp

@night_stalker
~void | nuke | stun=0.1 slow=duration_night slowPct=movespeed_slow | dmg=damage unsure=1 note=ministun_value_not_in_data_duration_day_at_day
~crippling_fear | debuff | silence=duration_night | radius=radius note=duration_day_at_day
~darkness | buff vision | | dur=duration

@broodmother
~spawn_spiderlings | nuke farm summon | | dmg=damage travel=tracking
~spin_web | escape buff | | radius=radius
~insatiable_hunger | buff steroid | | dur=duration
~sticky_snare | init | root=root_duration | width=width
~silken_bola | nuke debuff | | dmg=impact_damage

@bounty_hunter
~shuriken_toss | nuke harass | slow=slow_duration slowPct=slow | dmg=bonus_damage travel=tracking
~jinada | harass farm | | dmg=bonus_damage travel=attack
~wind_walk | escape gapclose init | invis=duration stun=stun_duration | note=stun_on_first_attack_out_of_invis
~wind_walk_ally | save escape | invis=true | team=ally unsure=1
~track | debuff vision | vision=duration | dur=duration

@weaver
~the_swarm | debuff vision harass | | radius=radius dur=duration
~shukuchi | escape gapclose nuke farm | invis=duration | radius=radius dmg=damage
~time_lapse | save escape heal | | team=self
~time_lapse_ally | save heal | | team=ally

@jakiro
~dual_breath | nuke wave farm harass | slowPct=slow_movement_speed_pct | width=end_radius dps=burn_damage travel=linear
~ice_path | init | stun=stun_duration | radius=path_radius dmg=damage travel=delay delay=0.5 unsure=1
~liquid_fire | harass push farm | | radius=radius travel=attack
~liquid_ice | harass | slow=duration slowPct=movement_slow | travel=attack
~macropyre | nuke | | width=path_width dps=damage dur=duration

@batrider
~sticky_napalm | debuff harass farm wave | | radius=radius dur=duration
~flamebreak | nuke debuff | stun=stun_duration knockback=stun_duration | radius=explosion_radius dmg=damage_impact
~firefly | nuke escape farm | | radius=radius dps=damage_per_second
~flaming_lasso | init | stun=duration | dmg=damage note=drags_target

@chen
~penitence | debuff | slow=duration | dmg=damage
~divine_favor | heal buff save | heal=heal_rate | team=ally dur=duration
~holy_persuasion | summon farm | |
~hand_of_god | heal save | heal=heal_amount | note=global
~zealot | summon | | unsure=1

@spectre
~spectral_dagger | gapclose escape nuke harass | | radius=dagger_radius dmg=damage travel=linear
~haunt | init nuke | illusion=duration | note=global
~shadow_step | init gapclose | illusion=duration |
~reality | gapclose | blink=true |

@doom_bringer
~devour | farm | |
~scorched_earth | farm nuke buff gapclose | | radius=radius dps=damage_per_second dur=duration
~infernal_blade | nuke harass | stun=ministun_duration | travel=attack
~doom | init debuff | silence=duration mute=duration | dps=damage

@ancient_apparition
~cold_feet | harass | stun=stun_duration | dps=damage_per_second note=stun_if_target_stays_within_break_distance
~ice_vortex | debuff vision | | radius=radius dur=vortex_duration
~chilling_touch | harass nuke | slow=slow_duration slowPct=slow | dmg=damage travel=attack
~ice_blast | nuke debuff | | radius=radius_min note=no_healing_and_shatter
~ice_blast_release | nuke | |

@ursa
~earthshock | gapclose nuke farm | slow=4 slowPct=movement_slow | radius=shock_radius unsure=1 note=slow_duration_from_older_patches
~overpower | buff steroid farm | |
~enrage | save buff | | dur=duration team=self

@spirit_breaker
~charge_of_darkness | init gapclose | stun=stun_duration | radius=bash_radius note=global_vision_on_target
~bulldoze | buff escape gapclose | | dur=duration
~nether_strike | nuke init gapclose | blink=true | dmg=damage note=bashes_target
~planar_pocket | save | | radius=radius dur=duration team=ally unsure=1

@gyrocopter
~rocket_barrage | nuke farm harass | | radius=radius dur=barrage_duration
~homing_missile | nuke | stun=stun_duration | dmg=hit_damage travel=tracking
~flak_cannon | farm wave buff | | radius=radius
~call_down | nuke | slow=slow_duration slowPct=slow | radius=radius dmg=damage travel=delay delay=2 unsure=1

@alchemist
~acid_spray | farm debuff push | armor=duration | radius=radius dps=damage dur=duration
~unstable_concoction | nuke | stun=max_stun | radius=radius dmg=max_damage note=brew_then_throw
~unstable_concoction_throw | nuke | stun=max_stun | radius=midair_explosion_radius dmg=max_damage travel=tracking
~chemical_rage | buff steroid farm | | dur=duration
~berserk_potion | buff heal save | | team=ally dur=duration

@invoker
~quas | buff | |
~wex | buff | |
~exort | buff | |
~invoke | buff | |
~cold_snap | harass | stun=freeze_duration | dmg=freeze_damage dur=duration note=repeated_ministuns
~ghost_walk | escape | invis=duration slowPct=enemy_slow | team=self
~tornado | init nuke | cyclone=lift_duration | dmg=base_damage travel=linear
~emp | nuke debuff | | travel=delay delay=2.9 unsure=1 note=mana_burn
~alacrity | buff steroid | | team=ally dur=duration
~chaos_meteor | nuke push | | travel=delay delay=1.3 unsure=1
~sun_strike | nuke | | dmg=damage travel=delay delay=1.7 unsure=1 note=global
~forge_spirit | summon push farm | summon=spirit_duration |
~ice_wall | debuff | slow=slow_duration slowPct=slow | dur=duration
~deafening_blast | nuke debuff | knockback=knockback_duration disarm=knockback_duration | dmg=damage travel=linear unsure=1

@silencer
~curse_of_the_silent | nuke debuff harass | | radius=radius dur=duration
~glaives_of_wisdom | harass nuke | | travel=attack
~last_word | nuke debuff | silence=duration | dmg=damage
~global_silence | init | silence=@duration | note=global

@obsidian_destroyer
~arcane_orb | nuke harass | | travel=attack
~astral_imprisonment | save debuff nuke | banish=prison_duration | dmg=damage team=both
~sanity_eclipse | nuke | | radius=radius dmg=base_damage
~objurgation | save buff | shield=barrier_flat | team=self

@lycan
~summon_wolves | summon push farm vision | summon=wolf_duration |
~howl | debuff | | dur=howl_duration
~shapeshift | buff steroid gapclose | | dur=duration
~wolf_bite | buff | | team=ally

@brewmaster
~thunder_clap | nuke wave farm | slow=duration slowPct=movement_slow | radius=radius dmg=damage
~cinder_brew | debuff | slow=duration slowPct=movement_slow | radius=radius
~drunken_brawler | buff | |
~primal_split | escape init buff | | dur=duration

@shadow_demon
~disruption | save debuff | banish=disruption_duration illusion=illusion_duration | team=both
~shadow_poison | nuke harass | | radius=radius dmg=stack_damage travel=linear
~shadow_poison_release | nuke | |
~demonic_purge | debuff dispel | slow=@duration slowPct=max_slow dispelEnemy=true | dmg=purge_damage
~demonic_cleanse | dispel save | dispelSelf=true | team=ally
~disseminate | debuff | | radius=radius dur=duration

@lone_druid
~spirit_bear | summon | |
~savage_roar | save escape | fear=duration | radius=radius
~true_form | buff steroid | | dur=duration
~entangle | debuff | root=entangle_duration | radius=active_radius dmg=damage

@chaos_knight
~chaos_bolt | nuke | stun=stun_max | dmg=damage_max travel=tracking note=random_between_min_and_max
~reality_rift | init gapclose debuff | pull=true | dur=duration
~phantasm | summon push buff | illusion=illusion_duration |
~armageddon | nuke | | unsure=1

@meepo
~earthbind | init | root=duration | radius=radius travel=linear
~poof | nuke escape farm wave | | radius=radius dmg=poof_damage
~petrify | save | invuln=duration |
~fling_release | nuke | slow=fling_slow_duration slowPct=movement_slow | radius=impact_radius dmg=fling_damage

@treant
~natures_grasp | debuff nuke | slowPct=movement_slow | dps=damage_per_second dur=vines_duration
~leech_seed | heal nuke debuff | root=duration | radius=radius unsure=1 note=root_inferred_from_duration_key
~living_armor | heal save buff | heal=heal_per_second | team=ally dur=duration
~overgrowth | init | root=duration | radius=radius dps=damage
~eyes_in_the_forest | vision | vision=duration |

@ogre_magi
~fireblast | nuke | stun=stun_duration | dmg=fireblast_damage
~unrefined_fireblast | nuke | stun=stun_duration | dmg=base_damage
~ignite | nuke harass | slow=duration slowPct=slow_movement_speed_pct | dps=burn_damage travel=tracking
~bloodlust | buff steroid | haste=duration | team=ally
~smash | save buff | | team=ally dur=duration

@undying
~decay | nuke harass | | radius=radius dmg=decay_damage
~soul_rip | nuke heal | heal=damage_per_unit | radius=radius team=both
~tombstone | summon debuff | | radius=radius dur=duration
~flesh_golem | buff steroid | | dur=duration
~bite | nuke | | dmg=damage unsure=1

@rubick
~telekinesis | init | stun=lift_duration | radius=radius note=lands_and_stuns_nearby
~fade_bolt | nuke harass wave farm | | dmg=damage
~spell_steal | buff | |

@disruptor
~thunder_strike | nuke harass vision | slow=slow_duration slowPct=slow_amount | radius=radius dmg=strike_damage
~glimpse | debuff | | note=teleports_target_back
~kinetic_field | init debuff | | radius=radius dur=duration travel=delay delay=1.2 unsure=1
~static_storm | nuke debuff | silence=duration | radius=radius dmg=damage_max
~kinetic_fence | init debuff | | dur=duration

@nyx_assassin
~impale | init nuke | stun=duration | width=width dmg=impale_damage travel=linear
~jolt | nuke | |
~spiked_carapace | save | stun=stun_duration | dur=reflect_duration team=self
~vendetta | escape gapclose init nuke | invis=duration | dmg=bonus_damage
~mana_burn | nuke | |

@naga_siren
~mirror_image | farm push summon escape | illusion=illusion_duration invuln=invuln_duration |
~ensnare | init | root=duration | travel=tracking
~song_of_the_siren | save escape | sleep=duration | radius=radius
~reel_in | init | pull=@channel | radius=radius

@keeper_of_the_light
~illuminate | nuke wave farm | vision=vision_duration | radius=radius dmg=total_damage travel=linear
~radiant_bind | debuff | slow=duration slowPct=slow |
~will_o_wisp | init | | radius=radius note=hypnotize_pulses
~chakra_magic | buff | | team=ally
~spirit_form | buff | | dur=duration
~blinding_light | save escape nuke | knockback=knockback_duration blind=duration | radius=radius dmg=damage

@wisp
~tether | save heal buff gapclose | slowPct=slow | radius=radius team=ally
~spirits | nuke | | radius=explode_radius dmg=hero_damage
~overcharge | buff heal | | dur=duration
~relocate | save init escape | | note=global_teleport_and_return

@visage
~grave_chill | debuff buff harass | | dur=chill_duration
~soul_assumption | nuke | | dmg=soul_base_damage travel=tracking
~summon_familiars | summon push | |
~silent_as_the_grave | escape buff | invis=flight_duration |
~stone_form_self_cast | save | stun=stun_duration | radius=stun_radius dmg=stun_damage travel=delay delay=stun_delay
~summon_familiars_stone_form | init save | stun=stun_duration | radius=stun_radius dmg=stun_damage travel=delay delay=stun_delay

@slark
~dark_pact | dispel nuke escape | dispelSelf=true | radius=radius dmg=total_damage travel=delay delay=1.5 unsure=1
~pounce | init gapclose | leash=leash_duration blink=pounce_distance | radius=pounce_radius
~shadow_dance | escape buff heal | invis=duration |
~depth_shroud | save escape | invis=duration | radius=radius team=ally
~saltwater_shiv | harass | | travel=attack unsure=1

@medusa
~split_shot | farm | |
~mystic_snake | nuke wave farm debuff | | radius=radius dmg=snake_damage travel=tracking
~stone_gaze | init save | stun=stone_duration slowPct=slow | radius=radius dur=duration note=only_targets_facing_medusa
~gorgon_grasp | init nuke | root=duration | radius=radius dmg=damage

@troll_warlord
~switch_stance | buff | |
~whirling_axes_ranged | nuke harass | slow=axe_slow_duration | width=axe_width dmg=axe_damage travel=linear
~whirling_axes_melee | nuke wave farm | blind=blind_duration | radius=max_range dmg=damage
~battle_trance | buff save steroid | | dur=trance_duration

@centaur
~hoof_stomp | init nuke | stun=stun_duration | radius=radius dmg=stomp_damage
~double_edge | nuke farm | | radius=radius dmg=edge_damage
~stampede | save escape init | slow=slow_duration slowPct=slow_movement_speed haste=duration | radius=radius team=ally
~work_horse | save escape | | unsure=1
~mount | save escape | | team=ally unsure=1

@magnataur
~shockwave | nuke wave farm harass | slow=basic_slow_duration slowPct=movement_slow pull=pull_duration | width=shock_width dmg=shock_damage travel=linear
~empower | buff steroid farm | | team=ally dur=empower_duration
~skewer | init escape | slow=slow_duration slowPct=slow_pct pull=true | width=skewer_radius dmg=skewer_damage
~reverse_polarity | init nuke | stun=hero_stun_duration pull=true | radius=pull_radius dmg=polarity_damage
~horn_toss | init nuke | stun=stun_duration | radius=radius dmg=damage

@shredder
~whirling_death | nuke farm debuff | | radius=whirling_radius dmg=whirling_damage
~timber_chain | escape gapclose nuke | | radius=radius dmg=damage travel=linear
~chakram | nuke farm wave | slowPct=slow | radius=radius dmg=pass_damage dps=damage_per_second
~return_chakram | | |
~flamethrower | nuke | slowPct=move_slow_pct | width=width dps=damage_per_second

@bristleback
~viscous_nasal_goo | debuff harass | slow=goo_duration | travel=tracking
~quill_spray | nuke farm wave harass | | radius=radius dmg=quill_base_damage
~hairball | nuke | | radius=radius unsure=1

@tusk
~ice_shards | debuff nuke | | width=shard_width dmg=shard_damage dur=shard_duration travel=linear note=blocks_path
~snowball | init gapclose | stun=stun_duration | dmg=snowball_damage team=both
~tag_team | buff | slow=slow_duration slowPct=movement_slow | radius=radius
~drinking_buddies | save gapclose init | | team=ally
~walrus_punch | nuke | stun=1 | travel=attack unsure=1 note=air_time_not_in_data
~walrus_kick | debuff | slow=slow_duration slowPct=move_slow knockback=1 | dmg=damage

@skywrath_mage
~arcane_bolt | nuke harass | vision=vision_duration | travel=tracking
~concussive_shot | nuke harass | slow=slow_duration | radius=slow_radius dmg=damage travel=tracking
~ancient_seal | debuff | silence=seal_duration |
~mystic_flare | nuke | | radius=radius dmg=damage dur=duration

@abaddon
~death_coil | nuke heal save harass | heal=damage_heal | dmg=damage_heal team=both travel=tracking
~aphotic_shield | save dispel buff | shield=damage_absorb dispelSelf=true | radius=radius team=ally
~borrowed_time | save | | dur=duration team=self

@elder_titan
~echo_stomp | init nuke | sleep=sleep_duration stun=initial_stun_duration | radius=radius dmg=stomp_damage
~ancestral_spirit | nuke buff | | radius=radius dmg=damage_heroes
~earth_splitter | init nuke | slow=slow_duration slowPct=slow_pct | width=crack_width travel=delay delay=3.14 unsure=1
~move_spirit | | |
~return_spirit | | |

@legion_commander
~overwhelming_odds | nuke wave farm | | radius=radius dmg=damage
~press_the_attack | save dispel buff heal | dispelSelf=true | team=ally dur=duration
~duel | init | taunt=duration | dur=duration

@ember_spirit
~searing_chains | nuke debuff | root=duration | radius=radius dps=damage_per_second max=unit_count
~sleight_of_fist | nuke escape farm wave harass | invuln=true | radius=radius dmg=bonus_hero_damage note=invulnerable_while_jumping
~flame_guard | save buff farm nuke | shield=absorb_amount | radius=radius dps=damage_per_second dur=duration team=self
~fire_remnant | escape init nuke gapclose | | radius=radius dmg=damage
~activate_fire_remnant | escape init nuke gapclose | blink=true | radius=radius dmg=damage

@earth_spirit
~boulder_smash | nuke debuff | slow=duration slowPct=move_slow knockback=true | radius=radius dmg=rock_damage team=both
~rolling_boulder | escape gapclose init nuke | stun=stun_duration | radius=radius dmg=damage
~geomagnetic_grip | save nuke debuff | silence=duration pull=true | radius=radius dmg=rock_damage team=both
~stone_caller | buff | |
~petrify | save nuke | | dmg=damage team=both unsure=1
~magnetize | nuke debuff | silence=silence_duration | radius=cast_radius dps=damage_per_second

@terrorblade
~reflection | debuff | slow=illusion_duration slowPct=move_slow illusion=illusion_duration | radius=range
~conjure_image | summon push farm | illusion=illusion_duration |
~metamorphosis | buff steroid push farm | | dur=duration
~terror_wave | debuff escape | fear=fear_duration | dmg=damage
~sunder | save nuke | |

@phoenix
~icarus_dive | escape init nuke | slow=burn_duration slowPct=slow_movement_speed_pct | width=dash_width dps=damage_per_second
~icarus_dive_stop | | |
~fire_spirits | nuke debuff harass | | radius=radius dps=damage_per_second dur=duration
~launch_fire_spirit | nuke debuff harass | | radius=radius dps=damage_per_second dur=duration
~sun_ray | nuke heal | | radius=radius
~sun_ray_stop | | |
~sun_ray_toggle_move | buff | | note=toggles_moving_while_sun_ray
~supernova | init save | stun=stun_duration | radius=aura_radius dps=damage_per_sec

@oracle
~fortunes_end | dispel nuke | root=maximum_purge_duration dispelEnemy=true | radius=radius dmg=damage speed=bolt_speed travel=tracking
~fates_edict | save | disarm=duration | team=both note=ally_becomes_magic_immune
~purifying_flames | nuke heal | heal=total_heal_tooltip | dmg=damage team=both
~false_promise | save heal | invis=duration | team=ally dur=duration
~rain_of_destiny | heal nuke | | radius=radius dur=duration

@techies
~land_mines | nuke push | | radius=radius dmg=damage
~suicide | nuke escape init | stun=stun_duration | radius=radius dmg=damage
~sticky_bomb | nuke harass | slow=secondary_slow_duration slowPct=slow | radius=radius dmg=damage
~reactive_tazer | escape save | disarm=disarm_duration | radius=explosion_radius dmg=damage team=ally

@winter_wyvern
~arctic_burn | buff nuke harass | slow=damage_duration slowPct=move_slow | dur=duration
~splinter_blast | nuke | slow=slow_duration slowPct=movespeed_slow_tooltip | radius=split_radius dmg=damage travel=tracking
~cold_embrace | save heal | heal=heal_additive | team=ally dur=duration note=target_cannot_act_and_is_physical_immune
~winters_curse | init | taunt=duration | radius=radius

@arc_warden
~flux | nuke harass | slow=duration slowPct=move_speed_slow_pct | dps=damage_per_second
~magnetic_field | save buff | | radius=radius dur=duration team=ally
~spark_wraith | nuke farm wave | stun=ministun_duration | radius=radius dmg=spark_damage_base
~tempest_double | summon push farm | summon=duration |

@abyssal_underlord
~firestorm | nuke wave farm | | radius=radius dmg=wave_damage
~pit_of_malice | init | root=ensnare_duration | radius=radius
~dark_portal | escape push init | | note=team_teleport_portal

@monkey_king
~boundless_strike | init nuke | stun=stun_duration | radius=strike_radius
~mischief | escape | | note=disguise
~tree_dance | escape gapclose | |
~primal_spring | nuke init | slow=impact_slow_duration slowPct=impact_movement_slow | radius=impact_radius dmg=impact_damage
~wukongs_command | nuke init | | radius=second_radius dur=duration
~untransform | | |

@pangolier
~swashbuckle | nuke escape gapclose farm | slow=slow_duration slowPct=slow_percent | width=start_radius dmg=damage
~shield_crash | nuke escape buff | | radius=radius dmg=damage
~gyroshell | init escape | stun=stun_duration | radius=hit_radius dur=duration
~rollup | save escape | stun=stun_duration | radius=hit_radius dur=duration
~gyroshell_stop | | |

@dark_willow
~bramble_maze | init | root=latch_duration | dps=damage_per_tick
~bedlam | nuke | | radius=attack_radius dmg=attack_damage
~terrorize | init | fear=destination_status_duration | radius=destination_radius
~shadow_realm | escape save nuke | | dmg=damage dur=duration
~cursed_crown | init | stun=stun_duration | radius=stun_radius travel=delay delay=4 unsure=1

@grimstroke
~dark_artistry | nuke harass wave | slow=slow_duration slowPct=movement_slow_pct | width=end_radius dmg=damage travel=linear
~ink_creature | nuke debuff | silence=latch_duration | dmg=pop_damage travel=tracking
~spirit_walk | save init nuke | stun=max_stun | radius=radius dmg=max_damage team=ally
~soul_chain | init debuff | | radius=chain_latch_radius dur=chain_duration

@mars
~spear | init nuke | stun=stun_duration | width=spear_width dmg=damage travel=linear
~gods_rebuke | nuke harass farm | | radius=radius
~bulwark | save buff | | team=self
~arena_of_blood | init | | radius=radius dur=duration

@void_spirit
~aether_remnant | init | stun=pull_duration pull=pull_duration | radius=radius dmg=impact_damage
~dissimilate | escape nuke | | radius=damage_radius
~astral_step | nuke escape gapclose | slow=pop_damage_delay slowPct=movement_slow_pct blink=max_travel_distance | radius=radius dmg=pop_damage
~resonant_pulse | nuke save buff | | radius=radius dmg=damage team=self

@snapfire
~scatterblast | nuke harass wave | slow=debuff_duration slowPct=movement_slow_pct | width=blast_width_end dmg=damage
~firesnap_cookie | save escape init | stun=impact_stun_duration | radius=impact_radius dmg=impact_damage team=ally
~lil_shredder | buff steroid farm | |
~mortimer_kisses | nuke | slowPct=move_slow_pct | radius=impact_radius dmg=damage_per_impact
~spit_creep | nuke | stun=stun_duration slowPct=move_slow_pct | radius=impact_radius

@hoodwink
~acorn_shot | nuke harass | slow=debuff_duration slowPct=slow | dmg=acorn_shot_damage travel=tracking
~bushwhack | init nuke | stun=debuff_duration | radius=trap_radius dmg=total_damage note=needs_tree_near_target
~scurry | escape buff | | dur=duration
~sharpshooter | nuke | | width=arrow_width dmg=max_damage travel=linear
~hunters_boomerang | nuke debuff | | radius=radius dmg=damage
~decoy | escape | | dur=duration

@dawnbreaker
~fire_wreath | nuke farm | stun=smash_stun_duration | radius=smash_radius dmg=smash_damage
~celestial_hammer | nuke gapclose escape | slow=flare_debuff_duration slowPct=move_slow | radius=projectile_radius dmg=hammer_damage
~converge | escape gapclose | |
~solar_guardian | save init heal | stun=land_stun_duration | radius=radius dmg=land_damage team=ally note=global_to_ally

@marci
~grapple | nuke save | slow=debuff_duration slowPct=movement_slow_pct | radius=landing_radius dmg=impact_damage
~companion_run | gapclose escape init nuke | slow=debuff_duration | radius=landing_radius dmg=impact_damage
~bodyguard | buff heal | | team=ally dur=bodyguard_duration
~unleash | buff steroid | | radius=pulse_radius dur=duration

@primal_beast
~onslaught | init gapclose escape | stun=stun_duration | radius=knockback_radius dmg=knockback_damage
~trample | nuke farm escape | | radius=effect_radius dur=duration
~uproar | buff | |
~pulverize | nuke | stun=@channel | radius=splash_radius dmg=damage
~rock_throw | nuke | stun=stun_duration | radius=impact_radius dmg=base_damage

@muerta
~dead_shot | nuke | fear=ricochet_fear_duration | radius=radius dmg=damage
~the_calling | debuff | silence=silence_duration slowPct=aura_movespeed_slow | dmg=damage dur=duration
~gunslinger | buff | |
~pierce_the_veil | buff steroid | | dur=duration
~spectral_slug | nuke debuff | slow=duration slowPct=slow_pct knockback=knockback_duration | dmg=damage speed=projectile_speed travel=tracking unsure=1

@ringmaster
~spotlight | debuff vision | | radius=radius dur=duration unsure=1
~tame_the_beasts | nuke | fear=fear_duration_max | dmg=damage_max
~the_box | save escape | invis=invis_duration | team=ally
~wheel | init | stun=wheel_stun | radius=mesmerize_radius speed=projectile_speed
~impalement | nuke harass | slow=slow_duration slowPct=slow_percent | width=dagger_width dmg=damage_impact

@kez
~switch_weapons | buff | |
~echo_slash | nuke farm wave | | radius=katana_radius dmg=echo_base_damage
~grappling_claw | escape gapclose init | |
~kazurai_katana | nuke debuff | | unsure=1
~raptor_dance | nuke heal | invuln=invuln_period | radius=radius dmg=base_damage
~falcon_rush | buff gapclose | | dur=duration
~talon_toss | nuke debuff | silence=silence_duration | dmg=damage
~shodo_sai | save | stun=stun_duration | note=parry
~ravens_veil | escape | blind=blind_duration invis=buff_duration | radius=blast_radius

@largo
~amphibian_rhapsody | buff | | radius=radius
~song_fight_song | buff | | radius=radius
~song_double_time | buff escape | | radius=radius
~song_good_vibrations | heal | heal=heal_burst | radius=radius
~frogstomp | nuke | stun=stun_duration slowPct=slow | radius=radius dmg=damage_per_stomp
~croak_of_genius | debuff | | dur=duration unsure=1
~catchy_lick | nuke save | pull=pull_duration | dmg=damage team=both

@bex
~shriek | nuke | | width=projectile_width_end dps=damage_per_second_tooltip dur=@channel unsure=1
~howling_mass | escape buff | shield=shield_base | dur=duration unsure=1
~cosmic_horrors | nuke | | unsure=1
~eldritch_grasp | init | pull=max_pull_time | dps=damage_per_second dur=duration unsure=1
~engorge | nuke | | radius=radius dmg=engorge_damage unsure=1

# ---- second abilities: brewlings, alternates (facets / shard / scepter), unit abilities
@brewmaster
~earth_hurl_boulder | nuke | stun=duration | dmg=damage travel=tracking
~storm_cyclone | save debuff | cyclone=duration_hero |
~storm_dispel_magic | dispel nuke | dispelEnemy=true dispelSelf=true | radius=radius dmg=damage team=both
~storm_wind_walk | escape | invis=duration |
~fire_pull | init | pull=pull_duration | dmg=damage
~void_astral_pulse | nuke | slow=duration slowPct=slow | radius=radius
~drunken_haze | debuff | slow=duration slowPct=movement_slow |
@drow_ranger
~silence | debuff | silence=@duration | radius=silence_radius
@lone_druid
~savage_roar_bear | save escape | fear=duration | radius=radius
~spirit_bear_fetch | init | | dmg=damage unsure=1
~spirit_bear_return | escape | |
~rabid | buff steroid | | dur=rabid_duration
@techies
~stasis_trap | init | stun=stun_duration | radius=stun_radius
~remote_mines | nuke push | | radius=radius dmg=damage
~remote_mines_self_detonate | nuke | |
~focused_detonate | nuke | | radius=radius
@venomancer
~poison_nova | nuke | | radius=radius
~latent_poison | nuke debuff | stun=explosion_stun_duration slowPct=movement_slow | dmg=explosion_damage
@chen
~test_of_faith | nuke heal | | team=both dmg=damage_max
@lich
~frost_armor | save buff | slow=slow_duration slowPct=slow_movement_speed | team=ally
~dark_sorcery | buff steroid | | dur=duration
@ogre_magi
~frost_armor | save buff | slow=slow_duration slowPct=movespeed_slow | team=ally dur=duration
@omniknight
~repel | save buff | | team=ally dur=duration
~pacify | debuff | disarm=duration | radius=radius unsure=1
@dazzle
~weave | debuff buff | | radius=radius dur=duration team=both
~bad_juju | buff | |
@naga_siren
~deluge | nuke | slow=duration | radius=radius dmg=damage
@mirana
~solar_flare | buff | | dur=duration unsure=1
@rubick
~null_field | buff | | radius=radius
@shredder
~chakram_2 | nuke farm wave | slowPct=slow | radius=radius dmg=pass_damage dps=damage_per_second
~return_chakram_2 | | |
~twisted_chakram | nuke | | radius=radius dmg=damage
@morphling
~syntropy | harass | slow=slow_duration slowPct=movement_slow_max | travel=attack unsure=1
@juggernaut
~vaulted_strike | nuke gapclose | | unsure=1
~trinity | nuke | | unsure=1
@clinkz
~tar_bomb | harass debuff | slow=slow_duration slowPct=slow_movement_speed | radius=radius dmg=impact_damage
@ancient_apparition
~ice_age | nuke debuff | | radius=radius dur=duration unsure=1
@furion
~hedgerow | debuff | slowPct=movement_slow_pct | dur=duration unsure=1
~summon_fey | summon nuke | | dur=duration unsure=1
~arboreal_might | buff | | dur=duration unsure=1
@tidehunter
~arm_of_the_deep | nuke debuff | | width=projectile_width unsure=1
@life_stealer
~unfettered | save buff | immune=duration | team=self
@marci
~guardian | buff heal | | team=ally unsure=1
@luna
~lunar_grace | buff | | dur=duration unsure=1
@meepo
~megameepo | buff | | dur=duration unsure=1
@huskar
~inner_vitality | heal | heal=heal | team=ally unsure=1
@weaver
~geminate_attack | harass | | travel=attack
@zuus
~lightning_hands | buff | | unsure=1
@elder_titan
~echo_stomp_spirit | init nuke | sleep=sleep_duration | radius=radius dmg=stomp_damage
~fundamental_fury | buff | | radius=radius unsure=1
~fundamental_fury_spirit | buff | | radius=radius unsure=1
@beastmaster
~call_of_the_wild | summon vision | |
~hawk_dive | nuke | | unsure=1
@bounty_hunter
~lookout | vision | | radius=radius unsure=1
@spirit_breaker
~empowering_haste | buff | | dur=duration
@nyx_assassin
~burrow | buff | | unsure=1
~unburrow | | |
@shadow_demon
~soul_catcher | debuff | illusion=duration | radius=radius dur=duration
@abyssal_underlord
~dark_rift | escape push | | radius=radius
@troll_warlord
dark_troll_warlord_ensnare | init | root=duration |
dark_troll_warlord_raise_dead | summon | summon=duration |
"""

# Item actives: same format; items are not grouped by hero.
CURATED_ITEMS = r"""
item_blink | escape gapclose init | blink=@cast_range |
item_overwhelming_blink | escape gapclose init nuke | blink=@cast_range | radius=radius
item_swift_blink | escape gapclose init | blink=@cast_range |
item_arcane_blink | escape gapclose init | blink=@cast_range |
item_black_king_bar | save buff | immune=duration | team=self
item_force_staff | escape save gapclose | | team=both
item_hurricane_pike | escape save | | team=both
item_cyclone | save debuff dispel | cyclone=cyclone_duration dispelSelf=true dispelEnemy=true | team=both
item_wind_waker | save escape dispel | cyclone=cyclone_duration dispelSelf=true | team=both
item_sheepstick | | hex=sheep_duration |
item_orchid | debuff | silence=silence_duration |
item_bloodthorn | debuff | silence=silence_duration |
item_abyssal_blade | init | stun=stun_duration | note=blinks_to_target
item_rod_of_atos | init | root=duration |
item_gungir | init | root=duration | radius=radius
item_nullifier | debuff dispel | slow=slow_pct dispelEnemy=true | unsure=1
item_diffusal_blade | debuff dispel | dispelEnemy=true |
item_disperser | dispel save | dispelSelf=true | team=ally
item_ethereal_blade | nuke save | ethereal=duration | team=both
item_glimmer_cape | save | invis=duration | team=ally
item_shadow_amulet | save | invis=fade_time | team=ally
item_invis_sword | escape gapclose init | invis=windwalk_duration |
item_silver_edge | escape gapclose init | invis=windwalk_duration break_=backstab_duration |
item_lotus_orb | save dispel | dispelSelf=true | team=ally
item_manta | escape dispel farm | illusion=illusion_duration dispelSelf=true | team=self
item_satanic | save heal | | team=self
item_mask_of_madness | buff steroid | | team=self
item_mjollnir | buff farm | | team=ally
item_shivas_guard | nuke debuff | | radius=blast_radius
item_crimson_guard | save buff | | team=ally
item_pipe | save buff | shield=barrier_block | team=ally
item_guardian_greaves | save heal dispel | dispelSelf=true | team=ally
item_mekansm | heal save | heal=heal_amount | team=ally
item_holy_locket | heal save | | team=ally
item_solar_crest | buff debuff | | team=both
item_medallion_of_courage | debuff buff | | team=both
item_spirit_vessel | debuff heal | | team=both
item_urn_of_shadows | heal nuke | | team=both
item_heavens_halberd | debuff save | disarm=disarm_melee | unsure=1
item_refresher | buff | |
item_veil_of_discord | debuff | | radius=debuff_radius
item_dagon | nuke | | dmg=damage
item_dagon_2 | nuke | | dmg=damage
item_dagon_3 | nuke | | dmg=damage
item_dagon_4 | nuke | | dmg=damage
item_dagon_5 | nuke | | dmg=damage
item_blade_mail | save buff | | team=self
item_ghost | save | ethereal=duration | team=self
item_phase_boots | escape gapclose buff | | team=self
item_travel_boots | escape push | | note=teleport
item_travel_boots_2 | escape push | | note=teleport
item_tpscroll | escape push | | note=teleport
item_smoke_of_deceit | init | invis=duration |
item_ward_observer | vision | vision=lifetime |
item_ward_sentry | vision | vision=lifetime |
item_dust | vision | | radius=radius
item_gem | vision | |
item_magic_stick | heal | |
item_magic_wand | heal | |
item_faerie_fire | heal | |
item_flask | heal | | team=ally
item_clarity | buff | | team=ally
item_enchanted_mango | buff | | team=ally
item_tango | heal | |
item_bottle | heal | | team=self
item_quelling_blade | farm | |
item_bfury | farm | |
item_helm_of_the_dominator | summon farm | |
item_helm_of_the_overlord | summon farm | |
item_hand_of_midas | farm | |
item_armlet | buff steroid | | team=self
item_power_treads | buff | |
item_sphere | save | | team=ally
item_harpoon | gapclose init | pull=true |
item_bloodstone | heal buff | | team=self
item_eternal_shroud | save | | team=self
item_boots_of_bearing | buff gapclose | | team=ally
item_ancient_janggo | buff gapclose | | team=ally
item_meteor_hammer | nuke push | stun=stun_duration | radius=impact_radius travel=delay delay=max_duration
item_soul_ring | buff | | team=self
item_arcane_boots | buff | | team=ally
item_revenants_brooch | buff steroid | | team=self
item_phylactery | nuke | slow=slow_duration |
item_angels_demise | nuke | slow=slow_duration |
item_bullwhip | gapclose save escape | | team=both
item_essence_ring | heal | | team=self
item_ex_machina | buff | | team=self
item_pavise | save | shield=absorb_amount | team=ally
item_mirror_shield | save | | team=self
item_book_of_shadows | save | ethereal=duration | team=both
item_seer_stone | vision | | radius=radius
item_misericorde | buff | |
item_madstone_bundle | buff | |
"""
