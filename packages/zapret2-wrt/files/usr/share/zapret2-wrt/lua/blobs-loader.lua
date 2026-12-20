-- OpenWrt drop-in replacement for Flowseal lua/blobs.lua
-- Loads all 27 fake packet blobs into global Lua variables (_G[name])
-- using layered directory lookup (User -> Preset -> System) with optional
-- blobs-map.lua table overrides and environment variable overrides.

local log = DLOG or print

-- Exact 27 blob name -> filename mappings from upstream Flowseal lua/blobs.lua
local blobs = {
	ACTIVE_DISCORD   = "ACTIVE_DISCORD_UDP.bin",
	ACTIVE_GAME      = "ACTIVE_GAME_UDP.bin",
	quic_4pda        = "quic_initial_4pda_to.bin",
	quic_5ka         = "quic_initial_5ka_ru.bin",
	quic_lemana      = "quic_initial_lemana_pro.bin",
	quic_rutube      = "quic_initial_rutube_ru.bin",
	quic_steam_chat  = "quic_initial_steam_chat_com.bin",
	quic_steamcomm   = "quic_initial_steamcommunity_com.bin",
	quic_steamstatic = "quic_initial_steamstatic_com.bin",
	quic_tencent     = "quic_initial_tencent_com.bin",
	quic_google      = "quic_initial_www_google_com.bin",
	quic_google2     = "quic_initial_www_google_com_2.bin",
	quic_google3     = "quic_initial_www_google_com_3.bin",
	stun             = "stun.bin",
	stun2            = "stun2.bin",
	tls_4pda         = "tls_clienthello_4pda_to.bin",
	tls_5ka          = "tls_clienthello_5ka_ru.bin",
	tls_awswaf       = "tls_clienthello_awswaf_com.bin",
	tls_onetrust     = "tls_clienthello_max_ru.bin",
	tls_sochi_park   = "tls_clienthello_sochi_park.bin",
	tls_steam_chat   = "tls_clienthello_steam_chat_com.bin",
	tls_steamstatic  = "tls_clienthello_steamstatic_com.bin",
	tls_teamspeak    = "tls_clienthello_teamspeak_com.bin",
	tls_google       = "tls_clienthello_www_google_com.bin",
	tls_google2      = "tls_clienthello_www_google_com_2.bin",
	tls_google3      = "tls_clienthello_www_google_com_3.bin",
	tls_sferum       = "tls_clienthello_www_sferum_ru.bin",
}

local function normalize_dir(env_name, default_dir)
	local val = os.getenv(env_name)
	if val == nil then
		val = default_dir
	end
	if val == "" then
		return nil
	end
	-- Strip trailing slashes unless the directory is root "/"
	while #val > 1 and val:sub(-1) == "/" do
		val = val:sub(1, -2)
	end
	return val
end

local function join_path(dir, file)
	if dir == "/" then
		return "/" .. file
	end
	return dir .. "/" .. file
end

local function normalize_bin_name(raw)
	if not raw then
		return nil
	end
	local name = raw:match("^%s*(.-)%s*$")
	if name == "" then
		return nil
	end
	-- Strip directory components to prevent path traversal outside fakes dirs
	name = name:gsub("\\", "/")
	name = name:match("([^/]+)$")
	if not name or name == "" or name == "." or name == ".." then
		return nil
	end
	if name:lower():sub(-4) ~= ".bin" then
		name = name .. ".bin"
	end
	return name
end

local user_dir   = normalize_dir("ZAPRET2_FAKES_USER_DIR", "/etc/zapret2-wrt/fakes")
local preset_dir = normalize_dir("ZAPRET2_FAKES_PRESET_DIR", "/etc/zapret2-wrt/presets/fakes")
local sys_dir    = normalize_dir("ZAPRET2_FAKES_SYS_DIR", "/usr/share/zapret2-wrt/fakes")

-- Optional blobs-map.lua overrides: load Preset first, then User so User wins
local function load_map_override(dir)
	if not dir then
		return
	end
	local map_path = join_path(dir, "blobs-map.lua")
	local f = io.open(map_path, "r")
	if not f then
		return
	end
	f:close()

	local chunk, load_err = loadfile(map_path)
	if not chunk then
		log("blobs-loader.lua: WARNING: failed to parse " .. map_path .. ": " .. tostring(load_err))
		return
	end

	local ok, result = pcall(chunk)
	if not ok then
		log("blobs-loader.lua: WARNING: failed to run " .. map_path .. ": " .. tostring(result))
		return
	end
	if type(result) ~= "table" then
		log("blobs-loader.lua: WARNING: " .. map_path .. " did not return a table")
		return
	end

	local merged = 0
	for k, v in pairs(result) do
		if type(k) == "string" and type(v) == "string" and v ~= "" then
			blobs[k] = v
			merged = merged + 1
		end
	end
	log("blobs-loader.lua: merged " .. merged .. " entries from " .. map_path)
end

load_map_override(preset_dir)
load_map_override(user_dir)

-- Environment variable overrides for active Discord / Game blobs (highest precedence)
local active_discord = normalize_bin_name(os.getenv("ZAPRET2_ACTIVE_DISCORD"))
if active_discord then
	blobs.ACTIVE_DISCORD = active_discord
	log("blobs-loader.lua: override ACTIVE_DISCORD = " .. active_discord)
end

local active_game = normalize_bin_name(os.getenv("ZAPRET2_ACTIVE_GAME"))
if active_game then
	blobs.ACTIVE_GAME = active_game
	log("blobs-loader.lua: override ACTIVE_GAME = " .. active_game)
end

-- Lookup order: User -> Preset -> System (skipping empty/disabled env dirs)
local folders = {}
if user_dir then
	table.insert(folders, user_dir)
end
if preset_dir then
	table.insert(folders, preset_dir)
end
if sys_dir then
	table.insert(folders, sys_dir)
end

local function load_blob_file(file)
	if #folders == 0 then
		return nil, "no fake directories configured for " .. file
	end

	local errors = {}
	for _, folder in ipairs(folders) do
		local path = join_path(folder, file)
		local f, err = io.open(path, "rb")
		if f then
			local data, read_err = f:read("*a")
			f:close()
			if not data then
				return nil, path .. ": " .. tostring(read_err)
			end
			return data, path
		end
		table.insert(errors, tostring(err))
	end

	return nil, table.concat(errors, "; ")
end

local names = {}
for name in pairs(blobs) do
	table.insert(names, name)
end
table.sort(names)

local count = 0
local problems = {}

for _, name in ipairs(names) do
	local data, path_or_err = load_blob_file(blobs[name])
	if not data then
		table.insert(problems, name .. " : " .. path_or_err)
	elseif data == "" then
		table.insert(problems, name .. " : " .. path_or_err .. " is empty")
	else
		if _G[name] ~= nil then
			log("blobs-loader.lua: WARNING: '" .. name .. "' already exists and will be overwritten")
		end
		_G[name] = data
		count = count + 1
		log("blobs-loader.lua: " .. name .. " = " .. path_or_err .. " (" .. #data .. " bytes)")
	end
end

if #problems > 0 then
	error("blobs-loader.lua: " .. #problems .. " of " .. #names .. " blobs failed:\n  " ..
		table.concat(problems, "\n  "), 0)
end

log("blobs-loader.lua: " .. count .. " blobs loaded")
