#!/usr/bin/env python3
"""Tests for stitchdrop_mcp.py against a pretend machine on 127.0.0.1. No real machine is touched.
Run:  python3 mcp/test_stitchdrop_mcp.py"""
import base64, http.server, json, os, struct, subprocess, sys, tempfile, threading

HERE = os.path.dirname(os.path.abspath(__file__))
RECEIVED = []


def make_pes(w_mm, h_mm):
    """Smallest thing with a valid PES/PEC header of the given size."""
    pec = bytearray(b"LA:test".ljust(19) + b"\r" + bytes(512 - 20))
    pec[48] = 0
    pec += bytes(8) + struct.pack("<HH", int(w_mm * 10), int(h_mm * 10)) + bytes(16) + b"\xff"
    return b"#PES0001" + struct.pack("<I", 12) + bytes(pec)


class Machine(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _ok(self, body, ctype, code=200):
        self.send_response(code); self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body))); self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("User-Agent") != "Design Database Transfer":
            return self._ok(b"", "text/plain", 403)
        self._ok(json.dumps({"name": "Test SE700", "version": "1.00", "apis": {"pedxml": {}},
                             "features": {"embwidth": 1000, "embheight": 1000}}).encode(), "application/json")

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        if self.headers.get("Content-Type", "").startswith("multipart/form-data"):
            RECEIVED.append(body)
            self.send_response(204); self.end_headers(); return
        self._ok(b"<respose_info><error_code>0</error_code><upload_size>4194304</upload_size>"
                 b"<upload_freesize>65536</upload_freesize><file_name>old.pes</file_name></respose_info>", "text/xml")


def main():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Machine)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    home = tempfile.mkdtemp()
    env = dict(os.environ, HOME=home, BROTHER_SCHEME="http", BROTHER_PORT=str(srv.server_address[1]))
    p = subprocess.Popen([sys.executable, os.path.join(HERE, "stitchdrop_mcp.py")], stdin=subprocess.PIPE,
                         stdout=subprocess.PIPE, text=True, env=env)
    n = [0]

    def rpc(method, params=None, notify=False):
        msg = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        if not notify:
            n[0] += 1; msg["id"] = n[0]
        p.stdin.write(json.dumps(msg) + "\n"); p.stdin.flush()
        if notify:
            return None
        r = json.loads(p.stdout.readline()); assert r["id"] == n[0], r
        return r

    def call(name, **args):
        r = rpc("tools/call", {"name": name, "arguments": args})["result"]
        return r["isError"], r["content"][0]["text"]

    passed = 0

    def check(what, cond, detail=""):
        nonlocal passed
        if not cond:
            p.kill(); sys.exit(f"FAIL: {what}\n{detail}")
        passed += 1; print("  ok  " + what)

    r = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}})
    check("initialize answers with the asked protocol and the tools capability",
          r["result"]["protocolVersion"] == "2025-06-18" and "tools" in r["result"]["capabilities"], r)
    rpc("notifications/initialized", notify=True)
    check("ping", rpc("ping")["result"] == {})
    tools = rpc("tools/list")["result"]["tools"]
    check("four tools, each with a schema", [t["name"] for t in tools] == ["find_machine", "machine_status", "send_file", "send_design"]
          and all(t["inputSchema"]["type"] == "object" for t in tools))
    check("unknown method is an error, not a crash", rpc("nope/nope")["error"]["code"] == -32601)

    bad, text = call("find_machine", ip="8.8.8.8")
    check("a public IP is refused", bad and "local network" in text, text)
    bad, text = call("find_machine", ip="127.0.0.1")
    check("find_machine by IP", not bad and json.loads(text)["machine"]["name"] == "Test SE700", text)
    check("the machine is remembered in ~/.stitchdrop.json", json.load(open(os.path.join(home, ".stitchdrop.json")))["ip"] == "127.0.0.1")
    bad, text = call("machine_status")
    s = json.loads(text)
    check("machine_status uses the remembered machine", not bad and s["embroidery_area_mm"] == [100.0, 100.0]
          and s["free_kb"] == 64 and s["design_names"] == ["old.pes"], text)

    good = make_pes(96, 96)
    bad, text = call("send_design", filename="my design (v2).pes", data_base64=base64.b64encode(good).decode())
    check("send_design sends a PES that fits", not bad and json.loads(text)["sent"] == "my_design_v2.pes"
          and json.loads(text)["design_mm"] == [96.0, 96.0], text)
    check("the machine received exactly those bytes, with the cleaned name",
          len(RECEIVED) == 1 and good in RECEIVED[0] and b'filename="my_design_v2.pes"' in RECEIVED[0])
    bad, text = call("send_design", filename="big.pes", data_base64=base64.b64encode(make_pes(120, 96)).decode())
    check("a design larger than the hoop is refused and not sent", bad and "Too big" in text and len(RECEIVED) == 1, text)
    bad, text = call("send_design", filename="x.pes", data_base64=base64.b64encode(b"not a pes").decode())
    check("bytes that are not a PES are refused", bad and "#PES" in text and len(RECEIVED) == 1, text)
    bad, text = call("send_design", filename="x.pes", data_base64="@@@")
    check("bad base64 is refused", bad and "base64" in text, text)
    bad, text = call("send_design", filename="x.exe", data_base64="AAAA")
    check("an extension the machine does not take is refused", bad and ".pes" in text, text)
    bad, text = call("send_design", filename="huge.dst", data_base64=base64.b64encode(bytes(70000)).decode())
    check("a design larger than the free memory is refused", bad and "memory" in text and len(RECEIVED) == 1, text)

    path = os.path.join(home, "from disk.pes")
    open(path, "wb").write(good)
    bad, text = call("send_file", path=path)
    check("send_file sends a file by path", not bad and json.loads(text)["sent"] == "from_disk.pes" and len(RECEIVED) == 2, text)
    bad, text = call("send_file", path=os.path.join(home, "missing.pes"))
    check("a missing file is reported", bad and "no file" in text, text)
    bad, text = call("send_design", filename="keep.pes", data_base64=base64.b64encode(good).decode(), save_copy=True)
    check("save_copy keeps the file in ~/Documents/StitchDrop",
          not bad and open(os.path.join(home, "Documents", "StitchDrop", "keep.pes"), "rb").read() == good, text)
    r = rpc("tools/call", {"name": "nope", "arguments": {}})
    check("an unknown tool is an error", "error" in r)

    p.stdin.close(); p.wait(timeout=5)
    check("the server exits cleanly when its input closes", p.returncode == 0)
    print(f"\n{passed} checks passed")


if __name__ == "__main__":
    main()
