#!/bin/bash
# Installs the StitchDrop MCP server and adds it to the Claude desktop app,
# so Claude can send designs to the machine for you.
# Run from the repo:  bash mcp/install.sh
#   bash mcp/install.sh --no-claude    install the files only, don't touch Claude's settings
set -e
SRC="$(cd "$(dirname "$0")" && pwd)"
LIB="$HOME/Library/Application Support/StitchDrop/mcp"
CFG="$HOME/Library/Application Support/Claude/claude_desktop_config.json"
PY="$(command -v python3 || true)"
[ -n "$PY" ] || { echo "python3 not found. Run 'python3' in Terminal once to install it, then try again."; exit 1; }

mkdir -p "$LIB"
cp "$SRC/stitchdrop_mcp.py" "$LIB/"
for f in brother_send.py stitchsend_core.py; do
  # in the repo the shared code is in ../core; the standalone download has it next to this script
  if [ -f "$SRC/$f" ]; then cp "$SRC/$f" "$LIB/"; else cp "$SRC/../core/$f" "$LIB/"; fi
done
xattr -cr "$LIB" 2>/dev/null || true
echo "Installed: $LIB/stitchdrop_mcp.py"

if [ "$1" = "--no-claude" ]; then
  echo
  echo "To use it from an MCP client, run:  $PY \"$LIB/stitchdrop_mcp.py\""
  exit 0
fi

if [ ! -d "$(dirname "$CFG")" ]; then
  echo
  echo "The Claude desktop app's settings folder was not found, so nothing was added to Claude."
  echo "Install Claude for Mac (https://claude.ai/download), open it once, then run this again."
  exit 0
fi

# Add (or update) the "stitchdrop" entry, keeping everything else in the file. A backup is kept.
"$PY" - "$CFG" "$PY" "$LIB/stitchdrop_mcp.py" <<'PYEOF'
import json, os, shutil, sys
cfg_path, py, server = sys.argv[1:4]
cfg = {}
if os.path.exists(cfg_path):
    with open(cfg_path) as f:
        text = f.read()
    if text.strip():
        try:
            cfg = json.loads(text)
        except ValueError:
            sys.exit(f"{cfg_path} is not valid JSON, so I left it alone. Fix it, or add the server by hand "
                     f"(see mcp/README.md).")
    shutil.copy2(cfg_path, cfg_path + ".stitchdrop-backup")
if not isinstance(cfg, dict) or not isinstance(cfg.get("mcpServers", {}), dict):
    sys.exit(f"{cfg_path} has an unexpected layout, so I left it alone. Add the server by hand (see mcp/README.md).")
entry = {"command": py, "args": [server]}
changed = cfg.setdefault("mcpServers", {}).get("stitchdrop") != entry
cfg["mcpServers"]["stitchdrop"] = entry
tmp = cfg_path + ".tmp"
with open(tmp, "w") as f:
    json.dump(cfg, f, indent=2)
    f.write("\n")
os.replace(tmp, cfg_path)
print(("Added" if changed else "Already present:") + " \"stitchdrop\" in " + cfg_path)
PYEOF

echo
echo "Now quit Claude completely (Cmd-Q) and open it again."
echo "The first time Claude looks for the machine, macOS asks to let Claude find devices"
echo "on your local network. Choose Allow."
echo
echo "Then ask Claude:  \"Find my embroidery machine\""
