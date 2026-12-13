-- KuroLadder engine (bots/kl): Valve's own "evasive_maneuvers" mode has no script file in the old base. For a bot that runs the
-- engine it is switched off here (the engine does its own saving and dodging); for every other bot this file
-- defines nothing and Valve's mode runs as before.
do
	local okKL, KLE = pcall(require, GetScriptDirectory() .. '/kl/entry')
	if okKL and type(KLE) == 'table' and KLE.Active(GetBot()) then
		function GetDesire()
			local bot = GetBot()
			if bot.klActive then return 0 end
			return BOT_MODE_DESIRE_NONE
		end
	end
end
