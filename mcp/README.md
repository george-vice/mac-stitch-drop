# Claude (MCP server)

Lets Claude send embroidery designs to your machine. You ask in a chat, for example “send this design to my machine”, and the design appears on the machine's embroidery screen. Nothing stitches until you start it there.

It is a [Model Context Protocol](https://modelcontextprotocol.io) server, so other MCP clients can use it too.

## Install

```bash
bash install.sh mcp
```

This copies the server to `~/Library/Application Support/StitchDrop/mcp/` and adds a `stitchdrop` entry to the Claude desktop app's settings file, `~/Library/Application Support/Claude/claude_desktop_config.json`. Everything else in that file is kept, and a backup is saved next to it as `claude_desktop_config.json.stitchdrop-backup`.

Then:

1. Quit Claude completely (Cmd-Q) and open it again.
2. Ask Claude: “Find my embroidery machine.”
3. macOS asks whether Claude may find devices on your local network. Choose **Allow**.

To install the files without changing Claude's settings: `bash mcp/install.sh --no-claude`.

## What Claude can do

| Tool | What it does |
|---|---|
| `find_machine` | Finds the machine on your Wi-Fi. Tries the remembered machine first, then scans. |
| `machine_status` | Name, firmware, embroidery area, free memory, and the designs stored on the machine. |
| `send_file` | Sends a file that is on your Mac, by its path. `.pes .dst .phc .phx .pen` go as they are; an Ink/Stitch `.svg` is converted by your installed Ink/Stitch first. |
| `send_design` | Sends a design Claude made in the chat, handed over directly, with no file on your Mac. Can also keep a copy in `~/Documents/StitchDrop`. |

The same checks as the other tools apply: a design that is larger than the embroidery area, or than the machine's free memory, is refused with the reason. The machine is shared with the other tools through `~/.stitchdrop.json`.

## Safety

- The server only talks to an address on a local network. A public IP address is refused.
- It reads a file only when asked to send it, and only the embroidery formats above.
- It uses only the Python 3 standard library and installs nothing else.

## Add it by hand

If the installer could not edit Claude's settings, add this to `claude_desktop_config.json` (use the output of `command -v python3` and your own user name):

```json
{
  "mcpServers": {
    "stitchdrop": {
      "command": "/usr/bin/python3",
      "args": ["/Users/YOU/Library/Application Support/StitchDrop/mcp/stitchdrop_mcp.py"]
    }
  }
}
```

## Remove it

Delete the `stitchdrop` entry from `claude_desktop_config.json`, restart Claude, and delete `~/Library/Application Support/StitchDrop/mcp/`.

## Tests

```bash
python3 mcp/test_stitchdrop_mcp.py
```

Runs the server against a pretend machine on `127.0.0.1`. No real machine is touched.
