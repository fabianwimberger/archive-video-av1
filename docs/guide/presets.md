---
icon: lucide/sliders-horizontal
---

# Presets

Presets are stored in the SQLite database and survive restarts.

## Built-in presets

| Preset | CRF | For |
|---|---|---|
| Default | 26 | General purpose |
| Animated | 35 | Animated content |
| Grainy | 26 | Keeps film grain (`film-grain=12:film-grain-denoise=1`) |
| Very Grainy | 26 | Keeps heavy grain (`film-grain=18:film-grain-denoise=1`) |

All four use encoder preset 4, 96k audio and a 1080p size limit. They cannot be edited or deleted, but can be duplicated.

**Auto speed** and **Auto grain** analyze the selected file and suggest settings.

## Your own presets

- Create them on the Presets page or save them from a past job's settings.
- Share them as JSON with import and export on the Presets page.
- The default preset is pre-selected on the Convert page.
