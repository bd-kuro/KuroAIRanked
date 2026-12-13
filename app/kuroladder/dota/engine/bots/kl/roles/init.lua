-- KuroLadder engine: role loader. kl/roles/pos<N>.lua when it exists, kl/roles/base.lua otherwise; a role module
-- may leave out any function and base's is used.
local Base = require(GetScriptDirectory() .. "/kl/roles/base")
local M = {}
local cache = {}
function M.Load(pos)
	pos = tonumber(pos) or 1
	local r = cache[pos]
	if r ~= nil then return r end
	local ok, mod = pcall(require, GetScriptDirectory() .. "/kl/roles/pos" .. pos)
	if not ok or type(mod) ~= "table" then mod = {} end
	r = setmetatable({ pos = pos, own = ok and type(mod) == "table" and next(mod) ~= nil }, { __index = function(_, k)
		local v = mod[k]
		if v ~= nil then return v end
		return Base[k]
	end })
	cache[pos] = r
	return r
end
return M
