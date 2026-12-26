--!nonstrict
local M = {}
local categories = {
  install = {
    { id = "repo", title = "Official packages", subtitle = "Search, select packages, then choose Install selected", glyph = "package" },
    { id = "aur", title = "AUR packages", subtitle = "Search, select packages, then choose Install selected", glyph = "package-import" },
    { id = "tui", title = "Terminal apps", subtitle = "Browse curated TUI packages", glyph = "terminal" },
    { id = "web", title = "Web app", subtitle = "Create a desktop launcher for a website", glyph = "world" },
    { id = "winexe", title = "Windows app", subtitle = "Test an .exe with Wine before adding it", glyph = "brand-windows" },
  },
  remove = {
    { id = "packages", title = "Packages", subtitle = "All installed packages, including AUR", glyph = "package-export" },
    { id = "tui", title = "Installed terminal apps", subtitle = "Installed curated TUI packages", glyph = "terminal" },
    { id = "web", title = "Installed web apps", subtitle = "Web apps made by this plugin", glyph = "world" },
    { id = "winexe", title = "Windows apps", subtitle = "Remove registered shortcuts; keep .exe and Wine data", glyph = "brand-windows" },
  },
}
local pending = {}
local serial = 0
-- Selection survives launcher searches; checkout is a separate, explicit action.
local basket = { repo = {}, aur = {} }
local MAX_BATCH = 20

local function basketCategory(category)
  if category == "tui" then return "repo" end
  return category
end

local function installerColors()
  return noctalia.getColor("primary") or "#7FC8FF",
    noctalia.getColor("surface") or "#0B0E13",
    noctalia.getColor("on_surface") or "#FFFFFF",
    noctalia.getColor("on_primary") or "#000000"
end

local function basketRows(category)
  local source = basketCategory(category)
  local names = basket[source]
  if not names or #names == 0 then return {} end
  local rows = {{
    id = "basket:install:" .. source,
    title = "Install selected (" .. #names .. ")",
    subtitle = table.concat(names, " · "),
    glyph = "package-import",
  }}
  for _, name in ipairs(names) do
    table.insert(rows, {
      id = "basket:remove:" .. source .. ":" .. name,
      title = "Remove " .. name .. " from selection",
      glyph = "x",
    })
  end
  table.insert(rows, {
    id = "basket:clear:" .. source, title = "Clear selection", glyph = "trash",
  })
  return rows
end

local function rowsWithBasket(category, term, results)
  local combined = {}
  if term == "" then
    for _, row in ipairs(basketRows(category)) do table.insert(combined, row) end
  end
  for _, row in ipairs(results) do table.insert(combined, row) end
  if term ~= "" then
    for _, row in ipairs(basketRows(category)) do table.insert(combined, row) end
  end
  return combined
end

local function codeDir()
  return noctalia.pluginDir() .. "/backend.py"
end
local function winexeDir()
  return noctalia.pluginDir() .. "/../winexe/"
end

local function setRows(text, rows)
  launcher.setResults(text, rows)
end

function M.query(text, legacyText)
  serial = serial + 1
  local thisSerial = serial
  pending = {}
  local legacy = legacyText ~= nil
  local oldMode = text
  if legacy then text = legacyText end
  local query = noctalia.string.trim(text)
  local mode, rest = query:match("^(%S+)%s*(.*)$")
  if legacy then
    mode = oldMode
    rest = query
  end
  if not categories[mode] then
    setRows(text, {
      { id = "mode:install", title = "Install", subtitle = "Packages, terminal, web, and Windows apps",
        glyph = "package-import", query = "install " },
      { id = "mode:remove", title = "Remove", subtitle = "Installed apps and AUR packages",
        glyph = "package-export", query = "remove " },
    })
    return
  end
  local category, term = rest:match("^(%S+)%s*(.*)$")
  local found = false
  for _, item in ipairs(categories[mode]) do
    if item.id == category then found = true end
  end
  if not found then
    -- A bare name after the prefix searches the main package source directly.
    if #rest >= 2 then
      category = mode == "install" and "repo" or "packages"
      term = rest
      found = true
    end
  end
  if not found then
    local rows = {}
    if mode == "install" then
      for _, source in ipairs({ "repo", "aur" }) do
        for _, row in ipairs(basketRows(source)) do table.insert(rows, row) end
      end
    end
    for _, item in ipairs(categories[mode]) do
      table.insert(rows, {
        id = "category:" .. item.id, title = item.title,
        subtitle = item.subtitle, glyph = item.glyph,
        -- Launcher retains the active prefix when a result drills in.
        query = (legacy and "" or mode .. " ") .. item.id .. " ",
      })
    end
    setRows(text, rows)
    return
  end
  if category == "web" and mode == "install" then
    setRows(text, {{
      id = "create:web", title = "Create web app",
      subtitle = "Enter name and HTTPS URL in the confirmation panel", glyph = "world",
    }})
    return
  end
  if category == "winexe" then
    if mode == "install" then
      setRows(text, {{ id = "create:winexe", title = "Add Windows app",
        subtitle = "Choose an .exe and test it with Wine first", glyph = "brand-windows" }})
      return
    end
    setRows(text, {{ id = "loading", title = "Loading Windows apps…", glyph = "loader" }})
    local started = noctalia.runAsync({ "python3", winexeDir() .. "backend.py", "--list", term }, function(result)
      if thisSerial ~= serial then return end
      if result.exitCode ~= 0 then
        setRows(text, {{ id = "error", title = "Could not list Windows apps",
          subtitle = result.stderr or "", glyph = "alert-circle" }})
        return
      end
      local ok, rows = pcall(noctalia.json.decode, result.stdout)
      if not ok or type(rows) ~= "table" then
        setRows(text, {{ id = "error", title = "Invalid app list", glyph = "alert-circle" }})
        return
      end
      local display = {}
      for index, row in ipairs(rows) do
        local key = "winexe:" .. index
        pending[key] = { mode = "remove", category = "winexe",
          identifier = row.id, name = row.name }
        table.insert(display, { id = key, title = row.name,
          subtitle = "Remove launcher (keeps .exe and Wine data)", glyph = "brand-windows" })
      end
      if #display == 0 then display[1] = { id = "empty", title = "No Windows apps found", glyph = "search" } end
      setRows(text, display)
    end)
    if not started then
      setRows(text, {{ id = "error", title = "Could not search apps", glyph = "alert-circle" }})
    end
    return
  end
  if category == "aur" and mode == "install" and #term < 2 then
    setRows(text, rowsWithBasket(category, term, {{ id = "hint", title = "Type at least 2 characters",
      subtitle = "Search " .. category .. " packages", glyph = "search" }}))
    return
  end

  setRows(text, rowsWithBasket(category, term, {{ id = "loading", title = "Searching…", glyph = "loader" }}))
  local started = noctalia.runAsync({ "python3", codeDir(), "search", mode, category, term }, function(result)
    if thisSerial ~= serial then return end
    if result.exitCode ~= 0 then
      setRows(text, rowsWithBasket(category, term, {{ id = "error", title = "Search failed",
        subtitle = result.stderr or "", glyph = "alert-circle" }}))
      return
    end
    local ok, rows = pcall(noctalia.json.decode, result.stdout)
    if not ok or type(rows) ~= "table" then
      setRows(text, rowsWithBasket(category, term, {{ id = "error", title = "Invalid search response", glyph = "alert-circle" }}))
      return
    end
    local display = {}
    for index, row in ipairs(rows) do
      local id = "item:" .. index
      pending[id] = { mode = mode, category = category, name = row.name,
        subtitle = row.subtitle, targets = row.targets }
      local glyph = "package"
      if category == "tui" then glyph = "terminal" end
      if category == "web" then glyph = "world" end
      local title = row.name
      if row.targets and #row.targets > 1 then
        title = table.concat(row.targets, " + ")
      end
      table.insert(display, { id = id, title = title,
        subtitle = mode == "install" and (category == "repo" or category == "aur" or category == "tui")
          and "Enter to add to selection · " .. (row.subtitle or "") or row.subtitle,
        glyph = glyph })
    end
    if #display == 0 then
      display[1] = { id = "empty", title = "No results", glyph = "search" }
    end
    setRows(text, rowsWithBasket(category, term, display))
  end)
  if not started then
    setRows(text, rowsWithBasket(category, term, {{ id = "error", title = "Could not start search", glyph = "alert-circle" }}))
  end
end

function M.activate(id, legacyId)
  if legacyId then id = legacyId end
  local basketAction, source, name = id:match("^basket:(%a+):(%a+):?(.*)$")
  if basketAction and basket[source] then
    if basketAction == "clear" then
      basket[source] = {}
      launcher.setQuery("install " .. source .. " ")
      return
    elseif basketAction == "remove" then
      for index, item in ipairs(basket[source]) do
        if item == name then table.remove(basket[source], index); break end
      end
      launcher.setQuery("install " .. source .. " ")
      return
    elseif basketAction == "install" then
      if #basket[source] == 0 then return end
      local chosen = {}
      for _, item in ipairs(basket[source]) do table.insert(chosen, item) end
      local selection = { mode = "install", category = source,
        name = table.concat(chosen, " "), targets = chosen,
        subtitle = source == "aur" and "AUR packages" or "Official packages" }
      local dir = noctalia.pluginDataDir()
      local payload = noctalia.json.encode(selection)
      if not dir or not payload then
        noctalia.notifyError("Package manager", "Could not open installer window")
        return
      end
      local accent, surface, foreground, onPrimary = installerColors()
      if noctalia.runAsync({
        "python3", noctalia.pluginDir() .. "/installer_window.py",
        payload, dir,
        noctalia.getConfig("enable_changes") == true and "true" or "false",
        accent, surface, foreground, onPrimary,
      }) then
        basket[source] = {}
      else
        noctalia.notifyError("Package manager", "Could not start installer window")
      end
      return
    end
  end
  local selected = pending[id]
  if id == "create:web" then
    selected = { mode = "install", category = "web", name = "", subtitle = "" }
  end
  if id == "create:winexe" or (selected and selected.category == "winexe") then
    local args = { "python3", winexeDir() .. "window.py",
      noctalia.getColor("primary") or "#D95757" }
    if id ~= "create:winexe" then
      table.insert(args, "remove")
      table.insert(args, selected.identifier)
      table.insert(args, selected.name)
    end
    if not noctalia.runAsync(args) then
      noctalia.notifyError("Windows app", "Could not open confirmation window")
    end
    return
  end
  if selected and selected.mode == "install" and (
      selected.category == "repo" or selected.category == "aur" or selected.category == "tui") then
    local source = basketCategory(selected.category)
    local names = selected.targets or { selected.name }
    local count = #basket[source]
    local newNames = {}
    for _, item in ipairs(names) do
      local exists = false
      for _, staged in ipairs(basket[source]) do
        if staged == item then exists = true; break end
      end
      for _, added in ipairs(newNames) do
        if added == item then exists = true; break end
      end
      if not exists then
        count = count + 1
        table.insert(newNames, item)
      end
    end
    if count > MAX_BATCH then
      noctalia.notifyError("Package manager", "Select at most " .. MAX_BATCH .. " packages")
      launcher.setQuery("install " .. selected.category .. " ")
      return
    end
    for _, item in ipairs(newNames) do table.insert(basket[source], item) end
    launcher.setQuery("install " .. selected.category .. " ")
    return
  end
  if selected then
    local dir = noctalia.pluginDataDir()
    local payload = noctalia.json.encode(selected)
    if not dir or not payload then
      noctalia.notifyError("Package manager", "Could not open installer window")
      return
    end
    local accent, surface, foreground, onPrimary = installerColors()
    local started = noctalia.runAsync({
      "python3", noctalia.pluginDir() .. "/installer_window.py",
      payload, dir,
      noctalia.getConfig("enable_changes") == true and "true" or "false",
      accent, surface, foreground, onPrimary,
    })
    if not started then
      noctalia.notifyError("Package manager", "Could not start installer window")
    end
  end
end

return M
