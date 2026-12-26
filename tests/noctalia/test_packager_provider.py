"""Launcher selection flow, exercised without installing any packages."""

from pathlib import Path
import shutil
import subprocess
import unittest


PROVIDER = (
    Path(__file__).resolve().parents[2]
    / "configs/noctalia/plugins/apex/package-manager/provider.luau"
)

# The provider uses the Lua subset of Luau so a stock Lua interpreter can
# exercise its callbacks with a simulated launcher and asynchronous backend.
HARNESS = r"""
local source = arg[1]
local category = arg[2]
local rows = {}
local query = nil
local launched = {}
local payload = nil
local colors = {
  primary = "#B58FFF",
  surface = "#000000",
  on_surface = "#E8D8FF",
  on_primary = "#000000",
}
launcher = {
  setResults = function(_, result) rows = result end,
  setQuery = function(value) query = value end,
}
noctalia = {
  string = { trim = function(value)
    return value:match("^%s*(.-)%s*$")
  end },
  pluginDir = function() return "/fake" end,
  pluginDataDir = function() return "/fake-data" end,
  getConfig = function() return true end,
  getColor = function(role) return colors[role] end,
  notifyError = function(_, message) error(message) end,
  json = {
    decode = function(text)
      if text == "vl" then return {{ name = "vlc", subtitle = "Package" }} end
      if text == "fi" then return {{ name = "firefox", subtitle = "Package" }} end
      return {}
    end,
    encode = function(value) payload = value; return "{}" end,
  },
  runAsync = function(args, callback)
    if callback then
      callback({ exitCode = 0, stdout = args[6] })
    else
      table.insert(launched, args)
    end
    return true
  end,
}
local provider = dofile(source)
local function search(term)
  provider.query("install " .. category .. " " .. term)
end
local function find(title)
  for _, row in ipairs(rows) do
    if row.title == title then return row end
  end
  error("Missing row " .. title)
end
local function select(title)
  provider.activate(find(title).id)
end
search("vl")
assert(rows[1].title == "vlc", "matching result should be first")
select("vlc")
assert(#launched == 0, "selection must not launch an installer")
assert(query == "install " .. category .. " ", "search must be reset after selection")
search("")
assert(rows[1].title == "Install selected (1)", "checkout should be visible")
search("fi")
assert(rows[1].title == "firefox", "search result must precede checkout")
select("firefox")
assert(#launched == 0)
search("")
assert(rows[1].title == "Install selected (2)")
select("Install selected (2)")
assert(#launched == 1 and launched[1][2] == "/fake/installer_window.py")
assert(launched[1][6] == "#B58FFF" and launched[1][7] == "#000000")
assert(launched[1][8] == "#E8D8FF" and launched[1][9] == "#000000")
assert(payload.category == category and #payload.targets == 2)
assert(payload.targets[1] == "vlc" and payload.targets[2] == "firefox")
assert(#launched == 1, "opening confirmation must not apply packages")
search("")
assert(rows[1].title ~= "Install selected (2)", "checkout clears the selection")
colors.primary = "#58A6FF"
colors.surface = "#010409"
search("vl")
select("vlc")
search("")
select("Install selected (1)")
assert(launched[2][6] == "#58A6FF" and launched[2][7] == "#010409",
  "new popups must use the current shell palette")
print("ok")
"""


class PackagerProviderTests(unittest.TestCase):
    @unittest.skipUnless(shutil.which("lua"), "Lua interpreter unavailable")
    def test_select_then_checkout_repo_and_aur(self):
        for category in ("repo", "aur"):
            with self.subTest(category=category):
                result = subprocess.run(
                    ["lua", "-", str(PROVIDER), category], input=HARNESS,
                    text=True, capture_output=True, check=False,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.strip(), "ok")


if __name__ == "__main__":
    unittest.main()
