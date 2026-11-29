---
version: alpha
name: universal-clipper-studio
description: Studio-grade design system and token specification for Universal Clipper Studio (Obsidian Cinema Console).
colors:
  bg-canvas: "#08090d"
  bg-deck: "#0e1118"
  bg-surface: "#141824"
  bg-surface-hover: "#1c2233"
  border-subtle: "#1c2130"
  border-medium: "#283046"
  border-highlight: "#3d496a"
  accent-flame: "#ff5e00"
  accent-amber: "#f59e0b"
  accent-cyan: "#06b6d4"
  accent-blurple: "#5865f2"
  accent-emerald: "#10b981"
  accent-rose: "#f43f5e"
  text-high: "#f8fafc"
  text-medium: "#94a3b8"
  text-low: "#64748b"
typography:
  sans:
    fontFamily: Plus Jakarta Sans
  mono:
    fontFamily: JetBrains Mono
  display:
    fontFamily: Plus Jakarta Sans
    fontSize: 22px
    lineHeight: 28px
    fontWeight: 800
  heading:
    fontFamily: Plus Jakarta Sans
    fontSize: 16px
    lineHeight: 22px
    fontWeight: 700
  subheading:
    fontFamily: Plus Jakarta Sans
    fontSize: 13px
    lineHeight: 18px
    fontWeight: 600
  body:
    fontFamily: Plus Jakarta Sans
    fontSize: 13px
    lineHeight: 20px
    fontWeight: 500
  code:
    fontFamily: JetBrains Mono
    fontSize: 12px
    lineHeight: 16px
    fontWeight: 600
  timecode:
    fontFamily: JetBrains Mono
    fontSize: 14px
    lineHeight: 18px
    fontWeight: 700
rounded:
  base: 6px
  md: 10px
  lg: 16px
  full: 9999px
spacing:
  xs: 4px
  sm: 8px
  md: 12px
  lg: 16px
  xl: 20px
  xxl: 28px
---

## Overview
Universal Clipper Studio is a precision video workstation designed for turning landscape desktop footage and streams into high-engagement 9:16 vertical shorts. Built on an Obsidian Cinema Console design language, it combines hardware-accelerated telemetry with tactical editing surfaces, high-contrast transport controls, tactile feedback indicators, and real-time WYSIWYG mobile previews.

## Colors
- **Obsidian Foundations**: Deep layered neutrals (`#08090d` master canvas, `#0e1118` studio deck, `#141824` control modules) evoke professional grading consoles like DaVinci Resolve while reducing luminance fatigue during long editing sessions.
- **Signal Accents**:
  - `accent-flame` (`#ff5e00`): Primary render trigger, active crop box bounding indicators, and cut range selections.
  - `accent-cyan` (`#06b6d4`): Playhead needle, timecode scrubbing markers, and frame stepping indicators.
  - `accent-emerald` (`#10b981`): Hardware AMF GPU acceleration active status and completed reel notifications.
  - `accent-blurple` (`#5865f2`): Secondary Discord voice and facecam bounding boxes.
  - `accent-amber` (`#f59e0b`): Warning safe-zone boundaries and caution alerts.
  - `accent-rose` (`#f43f5e`): Destructive operations and error telemetry.

## Themes
| Surface Role | Obsidian Cinema (Default) | Ultra-Contrast OLED Fallback |
| :--- | :--- | :--- |
| `bg-canvas` | `#08090d` | `#000000` |
| `bg-deck` | `#0e1118` | `#080808` |
| `border-subtle` | `#1c2130` | `#282828` |
| `text-high` | `#f8fafc` | `#ffffff` |

## Typography
- **Primary Interface**: `Plus Jakarta Sans` for clean, contemporary geometric legibility across headers, control labels, and buttons.
- **Timecode & Data Readouts**: `JetBrains Mono` with mandatory `tabular-nums` for all scrub counters, coordinate readouts, hotkey badges, and hardware stats.
- **Hierarchy Balance**: Headlines use `text-wrap: balance` to prevent awkward orphan words.

## Layout
- **Two-Column Command Center**:
  - Left Console Deck (1.2fr): 16:9 Cinema Source Monitor, multi-box precision bounding box editor, and precision transport scrubber with I/O cut range.
  - Right Console Deck (0.8fr): 9:16 Smartphone Simulator (270x480px rendered at 4.0× multiplier to 1080x1920px), Inspector parameters, and Render Master module.
- **Bottom Batch Drawer**: Fixed docked batch processing queue showing queued clips, quick export, and multi-render progress.
- **Z-Index Layering**:
  - Base surfaces: `1`
  - Drag handles and crop controls: `10`
  - Sticky studio top bar: `100`
  - Modals and toast notifications: `1000`

## Elevation & Depth
- **Precision Milled Borders**: Crisp 1px borders (`#1c2130` resting, `#283046` hover, `#3d496a` active) define panels without heavy drop shadows.
- **Tactile Glow Highlights**: Subtle directional luminescence (`0 0 20px rgba(255, 94, 0, 0.25)`) reserved strictly for active transport elements and the primary AMD GPU Render CTA.
- **Glass Shrouds**: Top bar and simulator safe-zone HUD use `backdrop-filter: blur(16px)` with semi-transparent surfaces (`rgba(14, 17, 24, 0.85)`).

## Shapes
- **Outer Decks**: `16px` (`--rounded-lg`) border radius with structural 18–20px interior gutters.
- **Control Inputs & Segmented Tabs**: `10px` (`--rounded-md`) border radius with high-contrast active states.
- **Telemetry Badges & Hotkey Pills**: `6px` (`--rounded-base`) to full pill (`9999px`) for quick scanability.

## Components
- **Cinema Source Monitor**: 16:9 canvas container with subtle grid backing, dual-box crop guides, and real-time resolution badge (`1080p • 60fps`).
- **Tactical Scrubber Track**: Filmstrip-style timeline with highlighted cut band, floating needle playhead, frame-step buttons, and hotkey pills (`[I]` Mark In, `[O]` Mark Out).
- **Freeform 2D Phone Simulator**: Realistic smartphone bezel featuring smooth corner handles for freeform moving and scaling of video card, sticker, text header, and subtitles.
- **Render Master Deck**: Hardware status monitor that transitions into an embedded HTML5 video player upon completion, complete with 1-click Download, Media Player launch, and Explorer reveal.

## Do's and Don'ts
### Do's
- MUST format all numbers, times, and timestamps with `tabular-nums` and monospace styling.
- MUST use subtle compositor transforms (`translateY(-1px)`) for button hover interactions.
- MUST provide keyboard shortcuts (`Space` toggle play, `Left`/`Right` arrow frame step, `I`/`O` mark in/out).
- MUST respect `prefers-reduced-motion` across all pulse and hover effects.

### Don'ts
- NEVER use generic purple-gradient SaaS card styling.
- NEVER animate layout properties like `width`, `height`, or `margin` during state transitions.
- NEVER hide or omit accessible `aria-label`s on icon-only transport buttons.
- NEVER leave inputs without associated `<label>` or `<label class="sr-only">`.
