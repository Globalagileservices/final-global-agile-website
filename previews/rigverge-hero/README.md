# RigVerge hero name preview

Isolated current truck hero. Background text is RIGVERGE, with font size increased exactly 10% (desktop 280→308 units; portrait/mobile 150→165 units), opacity set to 0.75, and bottom clearance raised from 16 to 32 units. A stationary clip window follows the existing road boundary and prevents text from painting over the black panel. Font family, blue color, motion controller and media are unchanged. The main website index.html is untouched.

Run from repository root in Android Termux:

```sh
python -m http.server 8082 --bind 127.0.0.1 --directory previews/rigverge-hero
```

Open http://localhost:8082 in Android Chrome. Original-name comparison: http://localhost:8082/baseline.html . No npm packages required. Google Fonts needs internet for the exact existing typeface, as on the current site.

Checks from repository root:

```sh
node previews/rigverge-hero/tests/name-only.cjs
node previews/rigverge-hero/tests/hero-scroll.cjs
node previews/rigverge-hero/tests/hero-compositor.cjs
```

Reference inspection: Animester backup README, manifest, example index, short study and Hero Animations 012 Repetitive Typography src/js/index.js. It is not an exact match for this hero. No replacement animation or demo video was selected or used; the existing hero is the baseline.

## Selected B: Dispatch Link moving mock

The index now shows orange RIG (#f37818) and blue VERGE (#2f63ff), opacity .4, tracking .15em, lowered toward bumper level with the original white-area clip. CSS layered bevel and perspective provide a 3D-style appearance (not a true extruded WebGL model). The small bridge between G/V has one scroll-driven pulse, and the faces have a restrained highlight sweep and slight perspective change. Reverse scroll reverses these effects. No autonomous perpetual wobble; reduced motion disables decorative movement.

The original hero controller and video/sprite bytes remain unchanged. Only assets/dispatch-link.css and assets/dispatch-link.js implement the decoration. No production/root website changes. Baseline remains available.

B2 increases visible bevel depth, adds machined face shading and moves the G/V bridge above the container occlusion area. Top-right B2 DISPATCH LINK identifies the loaded build. CSS/JS references are versioned to avoid stale assets.

## Bubble 1 (currently selected)

User selected the earlier all-blue glossy bubble screenshot, replacing the Dispatch Link direction for the current index. Rounded Lilita One font is bundled, with SVG gradient/specular lighting for a live 3D-style texture. This is not a true 3D mesh. Letter spacing .05em; blue-only saturated finish follows selected image. Letter top is 7% of truck height above the loaded truck top; bottom sits 5% of truck height above the road. Calculated from existing final driving poseAt(4), actual font ink metrics and overlay scale, not fixed viewport coordinates. White-area clipping remains. Old Dispatch Link assets/tests remain available as prior work but are not loaded by index. No site integration.


## Bubble 2: 20% larger
Wordmark width and height are exactly 1.2 times Bubble 1. Bottom anchor stays 0.05 truck heights above the road: height 1.224H, top road minus 1.274H. Tracking, texture, colors, controller and media unchanged. Badge BUBBLE 2 +20%; asset query bubble2.


## Bubble 3: another 20% larger
Width and height scale 1.2 times Bubble 2 (1.44 times Bubble 1). Height 1.4688H, top road minus 1.5188H, preserving bottom gap 0.05H. Tracking ratio, blue texture, truck and scroll unchanged. Cache version bubble3.
