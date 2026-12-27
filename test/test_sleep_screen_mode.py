"""Check the Transparent + Custom sleep screen mode wiring and routing.

Compiles the production SLEEP_SCREEN_MODE enum, SLEEP_SCREEN_VALUES table,
usesTransparentSleepPath(), and overlaySleepMode() with small host stubs,
and checks english.yaml and SleepActivity fallback/dispatch wiring.

Run: python3 test/test_sleep_screen_mode.py (requires a C++20 compiler).
"""

import os
import re
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
settings_header = (ROOT / "src/CrossPointSettings.h").read_text()
settings_list = (ROOT / "src/SettingsList.cpp").read_text()
sleep_activity = (ROOT / "src/activities/boot_sleep/SleepActivity.cpp").read_text()
bmp_viewer = (ROOT / "src/activities/util/BmpViewerActivity.cpp").read_text()
english_yaml = (ROOT / "lib/I18n/translations/english.yaml").read_text()


def block(source: str, signature: str) -> str:
  start = source.index(signature)
  opening = source.index("{", start)
  depth = 1
  end = opening + 1
  while depth:
    depth += (source[end] == "{") - (source[end] == "}")
    end += 1
  return source[start:end]


sleep_enum = block(settings_header, "enum SLEEP_SCREEN_MODE") + ";"
sleep_values_decl = block(settings_list, "static constexpr auto SLEEP_SCREEN_VALUES =") + "();"
uses_transparent = block(sleep_activity, "bool usesTransparentSleepPath(")
overlay_mode = block(bmp_viewer, "bool overlaySleepMode(")

assert 'STR_TRANSPARENT_CUSTOM: "Transparent + Custom"' in english_yaml, (
    "english.yaml must define STR_TRANSPARENT_CUSTOM"
)
assert re.search(
    r"case\s*\(CrossPointSettings::SLEEP_SCREEN_MODE::READER_TRANSPARENT_CUSTOM\):\s*return\s+renderCustomSleepScreen\(\);",
    sleep_activity,
), "SleepActivity::onEnter must route non-reader READER_TRANSPARENT_CUSTOM to renderCustomSleepScreen()"
assert re.search(
    r"if\s*\(usesTransparentSleepPath\(sleepScreen,\s*APP_STATE\.lastSleepFromReader\)\)",
    sleep_activity,
), "SleepActivity::onEnter must gate the transparent path on usesTransparentSleepPath()"
assert re.search(
    r"if\s*\(SETTINGS\.sleepScreen\s*==\s*CrossPointSettings::SLEEP_SCREEN_MODE::READER_TRANSPARENT_CUSTOM\)\s*\{\s*return\s+renderCustomSleepScreen\(\);\s*\}",
    sleep_activity,
), "renderTransparentCustomSleepScreen must fall back to renderCustomSleepScreen() for READER_TRANSPARENT_CUSTOM"

render_default = block(sleep_activity, "void SleepActivity::renderDefaultSleepScreen()")
assert "READER_TRANSPARENT_CUSTOM" not in render_default, (
    "renderDefaultSleepScreen must still clear to white for READER_TRANSPARENT_CUSTOM fallback"
)

program = f"""
#include <array>
#include <cassert>
#include <cstdint>

enum class StrId {{
  STR_NONE_OPT,
  STR_DARK,
  STR_LIGHT,
  STR_CUSTOM,
  STR_COVER,
  STR_COVER_CUSTOM,
  STR_QUICK_RESUME,
  STR_TRANSPARENT,
  STR_COVER_TRANSPARENT,
  STR_TRANSPARENT_CUSTOM,
}};

struct CrossPointSettings {{
  {sleep_enum}
  uint8_t sleepScreen = DARK;
}};

CrossPointSettings SETTINGS;

{uses_transparent}
{overlay_mode}

int main() {{
  // Existing persisted ordinals must remain unchanged.
  static_assert(CrossPointSettings::DARK == 0);
  static_assert(CrossPointSettings::LIGHT == 1);
  static_assert(CrossPointSettings::CUSTOM == 2);
  static_assert(CrossPointSettings::COVER == 3);
  static_assert(CrossPointSettings::COVER_CUSTOM == 4);
  static_assert(CrossPointSettings::BLANK == 5);
  static_assert(CrossPointSettings::QUICK_RESUME == 6);
  static_assert(CrossPointSettings::TRANSPARENT_CUSTOM == 7);
  static_assert(CrossPointSettings::COVER_TRANSPARENT == 8);
  static_assert(CrossPointSettings::READER_TRANSPARENT_CUSTOM == 9);
  static_assert(CrossPointSettings::SLEEP_SCREEN_MODE_COUNT == 10);

  {sleep_values_decl}
  static_assert(SLEEP_SCREEN_VALUES[CrossPointSettings::READER_TRANSPARENT_CUSTOM] == StrId::STR_TRANSPARENT_CUSTOM);
  static_assert(SLEEP_SCREEN_VALUES[CrossPointSettings::TRANSPARENT_CUSTOM] == StrId::STR_TRANSPARENT);
  static_assert(SLEEP_SCREEN_VALUES[CrossPointSettings::COVER_TRANSPARENT] == StrId::STR_COVER_TRANSPARENT);

  for (uint8_t mode = 0; mode < CrossPointSettings::SLEEP_SCREEN_MODE_COUNT; ++mode) {{
    const bool expectedFromReader = mode == CrossPointSettings::TRANSPARENT_CUSTOM ||
                                    mode == CrossPointSettings::COVER_TRANSPARENT ||
                                    mode == CrossPointSettings::READER_TRANSPARENT_CUSTOM;
    const bool expectedOutsideReader = mode == CrossPointSettings::TRANSPARENT_CUSTOM ||
                                       mode == CrossPointSettings::COVER_TRANSPARENT;
    assert(usesTransparentSleepPath(mode, true) == expectedFromReader);
    assert(usesTransparentSleepPath(mode, false) == expectedOutsideReader);

    SETTINGS.sleepScreen = mode;
    assert(overlaySleepMode() == expectedFromReader);
  }}
  return 0;
}}
"""

with tempfile.TemporaryDirectory(prefix="sleep-screen-mode-") as directory:
  source = Path(directory) / "test.cpp"
  executable = Path(directory) / "test"
  source.write_text(program)
  subprocess.run(
      [os.environ.get("CXX", "c++"), "-std=c++20", "-Wall", "-Wextra", str(source), "-o", str(executable)],
      check=True,
  )
  subprocess.run([str(executable)], check=True)
print("Sleep screen mode regression checks passed")
