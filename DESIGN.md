---
version: alpha
name: universal-clipper-studio
description: Design system and token specifications for Universal Clipper Studio (9:16 Vertical Video Studio).
colors:
  background-base: "#0c0d10"
  background-surface: "#14161b"
  background-card: "#1c1e26"
  border-default: "#292d38"
  border-focus: "#6366f1"
  primary: "#f57814"
  accent: "#6366f1"
  discord: "#5865f2"
  success: "#10b981"
  danger: "#ef4444"
  text-primary: "#f3f4f6"
  text-muted: "#9ca3af"
typography:
  sans:
    fontFamily: Plus Jakarta Sans
  mono:
    fontFamily: JetBrains Mono
  display:
    fontFamily: Plus Jakarta Sans
    fontSize: 20px
    lineHeight: 28px
    fontWeight: 800
  heading:
    fontFamily: Plus Jakarta Sans
    fontSize: 16px
    lineHeight: 24px
    fontWeight: 700
  body:
    fontFamily: Plus Jakarta Sans
    fontSize: 14px
    lineHeight: 20px
    fontWeight: 500
  code:
    fontFamily: JetBrains Mono
    fontSize: 13px
    lineHeight: 18px
    fontWeight: 600
rounded:
  base: 6px
  md: 10px
  lg: 14px
  full: 9999px
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 20px
  xxl: 24px
---

## Overview
Universal Clipper Studio is a high-performance desktop-first web studio for transforming landscape desktop footage into 9:16 mobile reels and shorts with hardware AMD AMF GPU encoding. The interface adopts a dark, cyber-grade production console aesthetic with high-contrast neon accents, crisp data displays, and real-time canvas simulators.

## Colors
- **Surface Foundations**: High-contrast layered dark neutrals (`#0c0d10` base, `#14161b` panels, `#1c1e26` cards) designed for focused video editing sessions without eye fatigue.
- **Accents**:
  - `primary` (`#f57814`): Core branding and primary render action triggers.
  - `accent` (`#6366f1`): Precision crop controls and active tool modes.
  - `discord` (`#5865f2`): Discord voice tracker and secondary facecam crops.
  - `success` (`#10b981`): Hardware GPU acceleration active indicators and completed jobs.
  - `danger` (`#ef4444`): Destructive operations and error states.

## Themes
| Surface Role | Default (Dark Console) | High-Contrast Fallback |
| :--- | :--- | :--- |
| `background-base` | `#0c0d10` | `#000000` |
| `background-surface` | `#14161b` | `#111111` |
| `border-default` | `#292d38` | `#444444` |
| `text-primary` | `#f3f4f6` | `#ffffff` |

## Typography
- **UI & Headings**: `Plus Jakarta Sans` for clean geometric legibility at small sizes and high-impact headings.
- **Data & Timestamps**: `JetBrains Mono` with mandatory `tabular-nums` for scrubber playheads, cut durations, coordinates, and render timers to prevent layout jitter during scrub.
- **Headings**: Use `text-wrap: balance` for titles and modal headers.

## Layout
- **Two-Column Desktop Console**:
  - Left Panel (1.15fr): Source video inspection, interactive multi-box cropper, and precision transport scrubber.
  - Right Panel (0.85fr): 9:16 Mobile Canvas Simulator (270x480px scaled 1:4 to 1080x1920px), text overlay controls, and render studio.
- **Responsive Stacking**: Collapses into a single vertical scroll column at viewports below 1280px.
- **Fixed z-index Scale**:
  - Base content: `1`
  - Drag handles & overlay controls: `10`
  - Sticky navigation header: `100`

## Elevation & Depth
- **Depth Layers**: Three subtle tiers formed by background lightness differences (`#0c0d10` → `#14161b` → `#1c1e26`) bounded by 1px solid borders (`#292d38`).
- **Glow Accents**: 12–15px soft colored shadows (`rgba(245, 120, 20, 0.35)`) used strictly on active crop boxes and primary rendering triggers.

## Shapes
- **Panels**: `14px` (`--radius-lg`) rounded containers with 18px inner padding.
- **Interactive Controls & Inputs**: `10px` (`--radius-md`) rounded elements with 9px vertical padding.
- **Badges & Pills**: `6px` (`--radius-base`) to `20px` pill radius for concise status labels.

## Components
- **Precision Scrubber**: Dedicated timeline track with interactive range markers (`Mark In`, `Mark Out`), playhead indicator, and 0.1s frame stepping controls.
- **Freeform 2D Canvas**: 9:16 mobile canvas simulator supporting full horizontal and vertical coordinate transforms with 4 corner resize handles (`NW`, `NE`, `SW`, `SE`).
- **In-Studio Video Player**: HTML5 video playback card embedded directly in the canvas panel upon render completion with 1-click Download, Reveal in Explorer, and Media Player actions.

## Do's and Don'ts
### Do's
- MUST use `tabular-nums` for all timecode, coordinate, and duration readouts.
- MUST label all form controls with semantic `<label for="...">` or accessible `aria-label` attributes.
- MUST support keyboard navigation (`Tab`, `Space`, `Enter`, `Left`/`Right` arrow stepping) across all interactive elements.
- MUST respect `prefers-reduced-motion` media queries on pulsating or entrance animations.

### Don'ts
- NEVER animate layout properties (`width`, `height`, `top`, `left`, `margin`) during transitions; use compositor-only `transform` and `opacity`.
- NEVER remove focus outlines without providing a high-visibility replacement (`box-shadow: 0 0 0 3px var(--accent-glow)`).
- NEVER use unlabelled icon-only buttons.
- NEVER block paste events on file path or text inputs.
