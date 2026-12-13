-- Wraith King (reference hero module: melee carry, one stun).
local H = {}
H.name = "npc_dota_hero_skeleton_king"
H.spells = {
	skeleton_king_hellfire_blast = { use = { fight = true, harass = { minMana = 0.75 }, chaser = true } },
}
-- Reincarnation needs its mana: keep it once the ultimate is trained
function H.Reserve(ctx)
	local ab = ctx.bot:GetAbilityByName("skeleton_king_reincarnation")
	if ab ~= nil and ab:GetLevel() > 0 and ab:GetCooldownTimeRemaining() < 3 then return ab:GetManaCost() end
	return 0
end
return H
