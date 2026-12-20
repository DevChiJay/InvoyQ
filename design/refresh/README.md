# InvoyQ design refresh (v1.4) — files for Claude Code

From the Claude Design project https://claude.ai/artifact/LJTJGbWYXEzBgbJKHR76ZM (pages "Refresh of current app" and "Web refresh" only; the "First pass (redesign)" page is rejected and not included).

- tokens/tokens.json — the design tokens (colours, type, spacing, radius, shadows). Source of truth for the theme in both apps.
- tokens/invoyq-tokens.css — the same tokens as CSS variables (ready for the web app).
- brand/invoyq-logo.svg
- mobile/*.dc.html, web/*.dc.html — the refreshed screens as HTML. Read them for exact layout, spacing and token use. The small "-Offline", "-Loading", "-Empty", "-Error", "-Extracted", "-LowStock" files are state variants of the main screen.
- Optional: PNG exports of each screen in png/ for a quick visual check.
