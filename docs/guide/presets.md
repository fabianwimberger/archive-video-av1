---
icon: lucide/sliders-horizontal
---

# Presets

Presets are stored in the SQLite database and survive restarts.

- **Built-in presets** (`Default`, `Animated`, `Grainy`, `Very Grainy`) cannot be edited or deleted, but can be duplicated.
- **User presets** are created on the Presets page or saved from a past job's settings.
- **Import / Export** shares presets as JSON on the Presets page.
- **Default preset** is pre-selected on the Convert page.

## Built-in presets

| Preset | Settings |
|--------|----------|
| Default | CRF 26, general purpose |
| Animated | CRF 35, optimized for animated content |
| Grainy | CRF 26, grain preservation (`film-grain=12:film-grain-denoise=1`) |
| Very Grainy | CRF 26, heavy grain preservation (`film-grain=18:film-grain-denoise=1`) |

**Auto Speed / Auto Grain** analyzes the selected file and suggests a preset
or grain settings.
