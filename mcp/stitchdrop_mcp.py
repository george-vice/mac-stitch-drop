#!/usr/bin/env python3
"""stitchdrop_mcp.py — lets an AI assistant (Claude and other MCP clients) send
embroidery files to a Brother Wi-Fi machine through Mac Stitch Drop.

A small Model Context Protocol server: JSON-RPC 2.0 over stdin/stdout, one
message per line. Python 3 standard library only, like the rest of the project.
All the machine talk is done by core/brother_send.py and stitchsend_core.py;
this file only exposes four tools:

    find_machine     look for the machine on the Wi-Fi (or check one IP)
    machine_status   hoop area, free memory, designs already on the machine
    send_file        send a file that is on this Mac, by path
    send_design      send a design handed over as base64 (no file needed)

Nothing is written to stdout except protocol messages; notes go to stderr.
"""
import base64
import binascii
import ipaddress
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
for _p in (HERE, os.path.join(HERE, "..", "core")):
    if os.path.isfile(os.path.join(_p, "stitchsend_core.py")):
        sys.path.insert(0, _p)
        break
import brother_send as bs          # noqa: E402
import stitchsend_core as core     # noqa: E402

NAME, VERSION = "stitchdrop", "1.0.0"
PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")
MAX_BYTES = 8 * 1024 * 1024        # far above any design; stops a runaway upload
NOT_FOUND = ("No Brother machine answered.\n"
             "• Is the machine switched on and joined to the same Wi-Fi as this Mac?\n"
             "• Allow the app that runs this server (for example Claude) under "
             "System Settings → Privacy & Security → Local Network.\n"
             "• Or pass the machine's IP (shown on the machine under Settings → Wireless LAN).")

IP_ARG = {"type": "string", "description": "The machine's IP address on the local network. "
          "Leave out to use the remembered machine, or to scan for one."}
TOOLS = [
    {"name": "find_machine",
     "description": "Find the Brother embroidery machine on this Mac's Wi-Fi network. Tries the remembered "
                    "machine first, then scans the local network (a few seconds). With `ip`, checks that one "
                    "address only. With `rescan` true, always scans. A single machine found is remembered for "
                    "later calls.",
     "inputSchema": {"type": "object", "properties": {
         "ip": IP_ARG,
         "rescan": {"type": "boolean", "description": "Scan the network even if a machine is remembered."}}},
     "annotations": {"title": "Find the embroidery machine", "readOnlyHint": True}},
    {"name": "machine_status",
     "description": "Report the machine's name, firmware, embroidery area in mm, free and total design memory, "
                    "and the names of the designs stored on it.",
     "inputSchema": {"type": "object", "properties": {"ip": IP_ARG}},
     "annotations": {"title": "Embroidery machine status", "readOnlyHint": True}},
    {"name": "send_file",
     "description": "Send one embroidery file that is on this Mac to the machine over Wi-Fi. Takes .pes .dst "
                    ".phc .phx .pen as they are; an Ink/Stitch .svg is converted to PES by the installed "
                    "Ink/Stitch first. Refuses a design that is larger than the embroidery area or the free "
                    "memory. The file appears on the machine's embroidery screen; nothing is stitched until "
                    "the person starts it there.",
     "inputSchema": {"type": "object", "required": ["path"], "properties": {
         "path": {"type": "string", "description": "Absolute path of the file on this Mac (~ is allowed)."},
         "ip": IP_ARG}},
     "annotations": {"title": "Send a file to the embroidery machine", "readOnlyHint": False,
                     "destructiveHint": False, "openWorldHint": False}},
    {"name": "send_design",
     "description": "Send a design to the machine without a file on this Mac: pass its bytes as base64. For "
                    ".pes .dst .phc .phx .pen. Same size and memory checks as send_file. Set `save_copy` to "
                    "also keep the file in ~/Documents/StitchDrop.",
     "inputSchema": {"type": "object", "required": ["filename", "data_base64"], "properties": {
         "filename": {"type": "string", "description": "Name to give the design, with its extension, "
                      "e.g. trex-quilt-hoop-v2.pes. Letters, digits, dot, dash and underscore are kept."},
         "data_base64": {"type": "string", "description": "The file's bytes, base64-encoded."},
         "save_copy": {"type": "boolean", "description": "Also save the file in ~/Documents/StitchDrop."},
         "ip": IP_ARG}},
     "annotations": {"title": "Send a design to the embroidery machine", "readOnlyHint": False,
                     "destructiveHint": False, "openWorldHint": False}},
]


class ToolError(Exception):
    pass


# ------------------------------------------------------------------ machine
def _check_ip(ip):
    try:
        a = ipaddress.ip_address(ip.strip())
    except ValueError:
        raise ToolError(f"{ip!r} is not an IP address.")
    if not a.is_private:
        raise ToolError(f"{ip} is not an address on a local network. This tool only talks to a machine on your own Wi-Fi.")
    return str(a)


def _describe(m):
    out = {"ip": m["ip"], "name": m["name"], "firmware": m.get("firmware")}
    if "area_mm" in m:
        out["embroidery_area_mm"] = list(m["area_mm"])
    if "free_kb" in m:
        out["free_kb"], out["total_kb"], out["designs_on_machine"] = m["free_kb"], m["total_kb"], m["files"]
    return out


def _machine(ip=None, rescan=False):
    """The machine to talk to: the given IP, else the remembered one, else the only one a scan finds."""
    if ip:
        m = core.probe(_check_ip(ip))
        if not m:
            raise ToolError(f"No Brother machine answered at {ip}.\n" + NOT_FOUND.split("\n", 1)[1])
        core.remember_machine(m)
        return m
    if not rescan:
        saved = core.load_cfg().get("ip")
        if saved:
            m = core.probe(saved)
            if m:
                return m
    found = core.scan_network()
    if not found:
        raise ToolError(NOT_FOUND)
    if len(found) > 1:
        raise ToolError("More than one machine answered. Call again with `ip`:\n"
                        + "\n".join(f"• {m['ip']}  {m['name']}" for m in found))
    core.remember_machine(found[0])
    return found[0]


def _safe_name(filename):
    stem, ext = os.path.splitext(os.path.basename(filename))
    if ext.lower() not in bs.EXTS:
        raise ToolError(f"{filename!r}: the machine takes {', '.join(sorted(bs.EXTS))} files.")
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", stem).strip("_.")
    return (stem or "design") + ext.lower()


def _deliver(machine, name, data):
    if len(data) > MAX_BYTES:
        raise ToolError(f"{name} is {len(data) / 1048576:.1f} MB, which is not a plausible embroidery design.")
    if not data:
        raise ToolError(f"{name} is empty.")
    is_pes = name.endswith(".pes")
    if is_pes and not data.startswith(b"#PES"):
        raise ToolError(f"{name} does not start with #PES, so it is not a PES file (damaged, or the wrong bytes).")
    facts = core.pes_facts(data) if is_pes else {"kb": len(data) / 1024}
    problem = core.fit_problem(facts, machine)
    if problem:
        raise ToolError(f"Not sent. {problem}")
    try:
        core.send_raw(machine, name, data)
    except core.UserError as e:
        raise ToolError(str(e))
    out = {"sent": name, "bytes": len(data), "machine": machine["name"], "ip": machine["ip"]}
    if "width_mm" in facts:
        out["design_mm"] = [facts["width_mm"], facts["height_mm"]]
        out["colour_steps"] = facts.get("colors")
    out["next"] = "On the machine, open the embroidery screen and choose the received design."
    return out


# ------------------------------------------------------------------ tools
def find_machine(ip=None, rescan=False, **_):
    return {"machine": _describe(_machine(ip, bool(rescan)))}


def machine_status(ip=None, **_):
    m = _machine(ip)
    out = _describe(m)
    try:
        out["design_names"] = bs.get_status(m["ip"])["files"]
    except Exception as e:
        out["note"] = f"Could not list the designs on the machine ({e})."
    return out


def send_file(path=None, ip=None, **_):
    if not path:
        raise ToolError("Give the path of the file to send.")
    path = os.path.expanduser(path)
    if not os.path.isfile(path):
        raise ToolError(f"There is no file at {path}.")
    ext = os.path.splitext(path)[1].lower()
    if ext == ".svg":
        try:
            data = core.export_pes(path)
        except core.UserError as e:
            raise ToolError(str(e))
        name = _safe_name(os.path.splitext(os.path.basename(path))[0] + ".pes")
    else:
        name = _safe_name(path)
        if os.path.getsize(path) > MAX_BYTES:
            raise ToolError(f"{path} is too large to be an embroidery design.")
        with open(path, "rb") as f:
            data = f.read()
    return _deliver(_machine(ip), name, data)


def send_design(filename=None, data_base64=None, save_copy=False, ip=None, **_):
    if not filename or not data_base64:
        raise ToolError("Give both `filename` and `data_base64`.")
    name = _safe_name(filename)
    try:
        data = base64.b64decode(re.sub(r"\s+", "", data_base64), validate=True)
    except (binascii.Error, ValueError):
        raise ToolError("`data_base64` is not valid base64.")
    out = _deliver(_machine(ip), name, data)
    if save_copy:
        folder = os.path.expanduser("~/Documents/StitchDrop")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)
        out["saved_copy"] = os.path.join(folder, name)
    return out


HANDLERS = {"find_machine": find_machine, "machine_status": machine_status,
            "send_file": send_file, "send_design": send_design}


# ------------------------------------------------------------------ protocol
def handle(msg):
    """Answer one JSON-RPC message; None for notifications."""
    mid, method, params = msg.get("id"), msg.get("method"), msg.get("params") or {}
    if method is None or mid is None:
        return None                                   # a response or a notification
    if method == "initialize":
        asked = params.get("protocolVersion")
        return {"jsonrpc": "2.0", "id": mid, "result": {
            "protocolVersion": asked if asked in PROTOCOLS else PROTOCOLS[0],
            "capabilities": {"tools": {}},
            "serverInfo": {"name": NAME, "version": VERSION},
            "instructions": "Sends embroidery designs to the user's Brother Wi-Fi machine on their home network. "
                            "Sending only places the design on the machine; the user starts stitching there. "
                            "Call find_machine first if a send reports that no machine answered."}}
    if method == "ping":
        return {"jsonrpc": "2.0", "id": mid, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}}
    if method == "tools/call":
        fn = HANDLERS.get(params.get("name"))
        if not fn:
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32602, "message": f"Unknown tool: {params.get('name')}"}}
        args = params.get("arguments") or {}
        try:
            if not isinstance(args, dict):
                raise ToolError("Arguments must be an object.")
            text, bad = json.dumps(fn(**args), indent=1, ensure_ascii=False), False
        except ToolError as e:
            text, bad = str(e), True
        except Exception as e:                        # never let one call take the server down
            text, bad = f"Unexpected error: {type(e).__name__}: {e}", True
        return {"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": text}], "isError": bad}}
    return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}


def main():
    out = sys.stdout
    sys.stdout = sys.stderr                           # a stray print must not corrupt the protocol stream
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            reply = handle(msg) if isinstance(msg, dict) else {
                "jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid request"}}
        if reply is not None:
            out.write(json.dumps(reply, ensure_ascii=False) + "\n")
            out.flush()


if __name__ == "__main__":
    main()
