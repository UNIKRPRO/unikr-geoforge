# Detailed User Guide — UNIKR GeoForge (English)

**[English](GUIDE_EN.md) | [Русский](GUIDE_RU.md)**

**Author:** Kazantsev Vladimir (Russia) — `unikr_1c@mail.ru`  
**Copyright © 2026 Kazantsev Vladimir. All Rights Reserved.**

---

## 1. Requirements & Installation

- **Blender:** 3.6, 4.0, 4.1, 4.2, 4.3, 4.4, 4.5 or newer.
- **External Dependencies:** None. The add-on is 100% self-contained inside Blender (uses built-in `numpy`, `bmesh`, and `mathutils`).
- **Internet Connection:** Required to download OpenStreetMap data and satellite tiles (automatically cached locally in `~/.unikr_geoforge_cache`). Full offline mode is also supported via a local `.osm` file and a local ortho image.

### Installation Steps
1. Download `unikr_geoforge-1.0.0.zip` from `dist/` (or the GitHub Releases page).
2. In Blender:
   - **Blender 4.2+**: `Edit → Preferences → Get Extensions` → click the top-right dropdown `⌄` → **Install from Disk...**
   - **Blender 3.6 – 4.1**: `Edit → Preferences → Add-ons` → **Install...**
3. Select `unikr_geoforge-1.0.0.zip`.
4. Check the box next to **UNIKR GeoForge** to enable it.
5. In the 3D Viewport press `N` → open the **UNIKR GeoForge** tab.

---

## 2. Selecting a Real-World Location

### Method A — Paste a Map Link (Fastest)
1. Open any location in **Yandex Maps**, **OpenStreetMap**, or **Google Maps**.
2. Copy the URL from your browser address bar (for example: `https://www.openstreetmap.org/#map=16/54.7209/20.5008` or `https://yandex.ru/maps/22/kaliningrad/?ll=20.500800%2C54.720900&z=16`).
3. In the **UNIKR GeoForge** panel, set the **Paste Radius (m)** (`250–600 m` is ideal for detailed first-person gameplay).
4. Click **Paste URL / Coordinates** — North, South, West, and East bounds are filled in automatically.

### Method B — Built-in Presets
Pick a ready-made location from the **Location** dropdown (e.g., **Kaliningrad — Ploshchad Pobedy & Cathedral**).

### Method C — Manual Coordinates
Enter WGS84 decimal bounding box coordinates (`South`, `West`, `North`, `East`) directly.

---

## 3. Satellite, Layers & Generation

### Satellite Imagery
- **Esri World Imagery (Free)** — recommended default, requires no API key.
- **Local Image File** — supply your own ortho PNG/JPG covering the selected bounding box.
- **Extract Roof Colors from Satellite** — samples each building's real roof color from the ortho image (terracotta tiles, green copper, blue metal, dark slate, etc.).
- **Ortho Texture on Flat Roofs** — projects the real aerial photo onto flat commercial/mall roofs.
- **Detect Trees from Satellite** — detects tree canopies in parks, alleys, and courtyards from the satellite image (excluding buildings, roads, parking lots, and plazas) and merges them with OSM `natural=tree` points.

### 3D Scene Layers (First-Person Tuned)
- **Curb Height (m)** — `0.14 m` by default, creating crisp curbs along plazas and sidewalks at player eye level.
- **Tree Spacing (m)** — minimum distance between satellite-detected trees (`5.5–8.0 m` works great for urban parks).
- **Godot Collisions (`-col`)** — appends `-col` to ground, road, plaza, and building objects so Godot 4 automatically generates `StaticBody3D` + `CollisionShape3D` on import.

Click **Generate 3D Map**. Depending on area size and network speed, generation takes ~3–25 seconds.

---

## 4. Exporting & Importing into Godot 4

1. In section **4. Export to Godot 4**, choose a `.glb` output path (you can save directly into your Godot project's `res://maps/` folder).
2. Click **Export to Godot 4 (.glb)**.
3. Two files are generated:
   - `<map_name>.glb` — complete 3D scene with packed PBR textures, clean hierarchy (`Ground`, `Buildings`, `Landmarks`, `Trees`), and `-col` collisions.
   - `<map_name>_metadata.json` — GPS origin, map dimensions in meters, landmark list (`landmarks`), and all tree transforms (`trees_instances`) for optional `MultiMeshInstance3D` instancing.
4. Open your project in **Godot 4**:
   - Drag the `.glb` into your scene (or right-click → *New Inherited Scene*).
   - Scale is **1 meter = 1 Godot unit** (a first-person camera at `1.65–1.75 m` matches real human eye height).
   - Collisions on `-col` objects work immediately — drop in a `CharacterBody3D` and walk around!

---

## 5. Tips for Best Results

- For maximum detail and fast iteration, generate city districts of **500×500 m to 1500×1500 m**.
- Major architectural landmarks (cathedrals, train stations, museums) are placed in the **Landmarks** collection so you can easily swap them with custom hero models in Godot if desired.
- If an Overpass API mirror is temporarily busy, the add-on automatically fails over across 3 mirrors, or you can load any locally saved `.osm` file.
