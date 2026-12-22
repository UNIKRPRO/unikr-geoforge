# UNIKR GeoForge

**[English](#english) | [Русский](#русский)**

> **Author:** Kazantsev Vladimir (Russia) — `unikr_1c@mail.ru`  
> **Copyright:** © 2026 Kazantsev Vladimir. All Rights Reserved.  
> **License:** Proprietary — modification, adaptation, or derivative works without the author's prior written consent are prohibited. See [LICENSE](LICENSE).

---

<a id="english"></a>
## English

**UNIKR GeoForge** is a self-contained Blender add-on (**Blender 3.6 – 5.0**, zero external Python dependencies) that combines **OpenStreetMap** vector data and **satellite imagery** to generate clean, game-ready 3D copies of real-world locations for **first-person games in Godot 4**.

### Key Features
- **One-Click Coordinate Paste** — the *Paste URL / Coordinates* button automatically parses links from **Yandex Maps**, **OpenStreetMap**, **Google Maps**, or raw `lat, lon` / `south, west, north, east` coordinates from your clipboard.
- **Clean Planar Roads & Intersections (Zero Z-Fighting)** — merges overlapping roadways via Blender's native C++ `delaunay_2d_cdt`, separating asphalt, cobblestone, parking lots, raised pedestrian plazas and platforms with 14 cm curbs, tramways (1.0 m gauge) & railways (1.52 m gauge) with 3D steel rails, parks, and water channels.
- **LOD2+ Buildings & Satellite Intelligence**:
  - full `building:part` and `min_height` support (automatically skips duplicate outer bounding boxes);
  - roof geometry: flat roofs with parapet walls (plus optional ortho projection), gabled, hipped, mansard, pyramidal, dome, and onion cupolas;
  - automatic per-building roof color extraction directly from satellite imagery;
  - architectural style classifier (`historical`, `soviet`, `modern`, `commercial`, `industrial`, `landmark`) + **baked PBR facade trimsheets** with ground-floor storefronts that export 1-to-1 to Godot 4;
  - notable landmarks (cathedrals, stations, museums) separated into a dedicated `Landmarks` collection.
- **Satellite + OSM Tree Placement** — detects real tree canopies from satellite imagery (excluding buildings, roads, parking lots, and plazas) and instances 3 low-poly tree templates scaled to each crown's radius.
- **One-Click Godot 4 Export (`.glb`)** — metric scale (`1 m = 1 unit`), Y-up orientation, packed PBR textures, automatic Godot `-col` collision suffixes, and a companion `*_metadata.json` file (GPS origin, landmark list, and tree transforms for `MultiMeshInstance3D`).

### Installation in Blender
1. Download the release archive: `dist/unikr_geoforge-1.0.0.zip`.
2. Open Blender (**3.6 – 5.0**):
   - **Blender 4.2+**: `Edit → Preferences → Get Extensions → (top-right dropdown) → Install from Disk...`
   - **Blender 3.6 – 4.1**: `Edit → Preferences → Add-ons → Install...`
3. Select `unikr_geoforge-1.0.0.zip` and enable **UNIKR GeoForge**.
4. Press `N` in the 3D Viewport and open the **UNIKR GeoForge** tab.

### Quick Start (3 Steps)
1. Pick a built-in preset (e.g. **Kaliningrad — Ploshchad Pobedy & Cathedral**) or copy any link from Yandex Maps / OpenStreetMap / Google Maps and click **Paste URL / Coordinates**.
2. Click **Generate 3D Map**.
3. Choose an output path and click **Export to Godot 4 (.glb)**, then drop the `.glb` into your Godot 4 project.

For detailed instructions, see **[GUIDE_EN.md](GUIDE_EN.md)**.

### Data Attribution
- Vector map data: **© OpenStreetMap contributors** (ODbL 1.0). Please include OpenStreetMap attribution when publishing games or projects built with OSM data.
- Satellite imagery: Esri World Imagery / Bing Aerial / custom XYZ URL or your own local georeferenced image.

---

<a id="русский"></a>
## Русский

**UNIKR GeoForge** — самодостаточный аддон для Blender (**Blender 3.6 – 5.0**, без установки сторонних Python-пакетов), который объединяет векторные данные **OpenStreetMap** и **спутниковые снимки**, чтобы автоматически создавать чистые, оптимизированные и узнаваемые 3D-локации реальных городов для игр **от первого лица в Godot 4**.

### Ключевые возможности
- **Вставка координат в 1 клик** — кнопка *«Вставить ссылку / координаты»* понимает ссылки из **Яндекс.Карт**, **OpenStreetMap**, **Google Maps**, а также координаты `lat, lon` или рамку `south, west, north, east`.
- **Чистые дороги и перекрёстки без z-fighting** — планарное объединение проезжей части через `delaunay_2d_cdt`, отдельные слои асфальта и брусчатки, парковки, приподнятые площади и платформы с бордюром 14 см, трамвайные (1.0 м) и ж/д (1.52 м) пути с 3D-рельсами, парки и водоёмы.
- **Здания LOD2+ с анализом спутника**:
  - полная поддержка `building:part` и `min_height` (без дублирования внешней коробки);
  - крыши: плоские с парапетом (и опциональной проекцией ортофото), двускатные, вальмовые, мансардные, пирамидальные, купола и луковки (`dome`, `onion`);
  - автоматическое извлечение реальных цветов крыш со спутникового снимка;
  - классификатор архитектурных стилей (`historical`, `soviet`, `modern`, `commercial`, `industrial`, `landmark`) + **запечённые PBR-тримшиты фасадов** с первым этажом-витриной, которые 1-в-1 экспортируются в Godot 4;
  - выделение знаковых объектов (соборы, вокзалы, музеи) в отдельную коллекцию `Landmarks`.
- **Деревья по спутнику + OSM** — автоматическое определение крон деревьев со спутникового снимка (за вычетом зданий, дорог и площадей) + инстансинг 3 вариантов low-poly деревьев под реальный радиус кроны.
- **Готовый экспорт в Godot 4 (`.glb`)** — масштаб `1 м = 1 ед.`, ориентация Y-up, упакованные PBR-текстуры, автоматические суффиксы коллизий `-col` и сопутствующий `*_metadata.json` (GPS-центр, список ориентиров и массив координат деревьев для `MultiMeshInstance3D`).

### Установка в Blender
1. Скачайте архив релиза: `dist/unikr_geoforge-1.0.0.zip`.
2. Откройте Blender (**3.6 – 5.0**):
   - **Blender 4.2+**: `Edit → Preferences → Get Extensions → (стрелка в правом верхнем углу) → Install from Disk...`
   - **Blender 3.6 – 4.1**: `Edit → Preferences → Add-ons → Install...`
3. Выберите `unikr_geoforge-1.0.0.zip` и включите галочку **UNIKR GeoForge**.
4. В окне 3D Viewport нажмите `N` и откройте вкладку **UNIKR GeoForge**.

### Быстрый старт (3 шага)
1. Выберите готовый пресет (например, **«Калининград — Площадь Победы и Собор»**) **или** скопируйте ссылку нужного места в Яндекс.Картах / OpenStreetMap / Google Maps и нажмите **«Вставить ссылку / координаты»**.
2. Нажмите **«Сгенерировать 3D-карту»**.
3. Укажите путь и нажмите **«Экспорт в Godot 4 (.glb)»** — затем перетащите `.glb` в папку вашего проекта Godot 4.

Подробное руководство на русском языке см. в файле **[GUIDE_RU.md](GUIDE_RU.md)**.

---

## Repository Structure / Структура репозитория

```text
unikr_geoforge/
├── __init__.py              # Blender add-on entry point (bl_info, register/unregister)
├── blender_manifest.toml    # Blender 4.2+ Extension manifest
├── LICENSE                  # Proprietary License (All Rights Reserved, EN + RU)
├── README.md                # Bilingual GitHub README (EN + RU)
├── GUIDE_EN.md              # Detailed User Guide (English)
├── GUIDE_RU.md              # Подробная инструкция пользователя (Русский)
├── core/                    # Projection, OSM/satellite/DEM fetchers, satellite CV
├── geometry/                # Planar roads, plazas, LOD2+ buildings, roofs, instanced trees
├── materials/               # Baked numpy PBR texture & material library
├── godot/                   # Scene assembly & Godot 4 .glb + metadata.json exporter
├── ui/                      # Blender N-panel, operators, URL/coord parser
├── tests/                   # Automated unit, Blender mock, and live OSM tests
└── dist/                    # Ready-to-install unikr_geoforge-1.0.0.zip
```

---

## Author & License / Авторство и лицензия

**Copyright © 2026 Kazantsev Vladimir (Russia)**  
E-mail: `unikr_1c@mail.ru`

All Rights Reserved. Free to use the unmodified add-on for personal and commercial projects. **Modification, adaptation, derivative works, or redistribution of modified versions without prior written consent of the author are strictly prohibited.** See [LICENSE](LICENSE).
