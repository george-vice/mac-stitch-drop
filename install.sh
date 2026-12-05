#!/bin/bash
# Install one or more Mac Stitch Drop tools.
#   bash install.sh quickaction    Finder right-click → Send to Brother
#   bash install.sh inkstitch      Inkscape / Ink/Stitch extension
#   bash install.sh app            StitchDrop.app (drag-and-drop window)
#   bash install.sh cli            `stitchdrop` terminal command
#   bash install.sh mcp            let Claude send designs (adds a server to the Claude desktop app)
#   bash install.sh all            the four tools above mcp (mcp changes Claude's settings, so ask for it by name)
set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
TOOLS=("$@")
if [ ${#TOOLS[@]} -eq 0 ]; then
  sed -n '2,8p' "$0" | sed 's/^# \{0,1\}//'
  exit 1
fi
[ "${TOOLS[0]}" = "all" ] && TOOLS=(quickaction inkstitch app cli)
for t in "${TOOLS[@]}"; do
  case "$t" in
    quickaction|inkstitch|app|cli|mcp) echo "== Installing $t"; bash "$ROOT/$t/install.sh"; echo ;;
    *) echo "Unknown tool: $t (choose quickaction, inkstitch, app, cli, mcp or all)"; exit 1 ;;
  esac
done
