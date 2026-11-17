# RigVerge hero name preview

Isolated current truck hero. Only the background text changes from Global Agile Services to RigVerge. Font, size, color, layering, motion controller and media are unchanged. The main website index.html is untouched.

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
