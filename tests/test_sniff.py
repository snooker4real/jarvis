import ctypes
import ctypes.util
import os
import stat
import sys
import tempfile
import time
from pathlib import Path

import sniff

tmp = Path(tempfile.mkdtemp())
sniff.BLOCKLIST = tmp / "blocklist"

# a hosts-style list: names, addresses, comments, localhost lines and junk
got = sniff.entries("# URLhaus\n127.0.0.1\tEvil.example # note\n0.0.0.0 0.0.0.0\n127.0.0.1 localhost\nplain.example\n203.0.113.9\nnot a name!!\n\n")
assert got == {"evil.example", "plain.example", "203.0.113.9", "not", "a", "name!!"} - {"not", "a", "name!!"} | set(), got

# the file is read again when it changes, and no file means an empty list
assert sniff.blocklist() == set()
sniff.BLOCKLIST.write_text("evil.example\n203.0.113.9\n")
assert sniff.blocklist() == {"evil.example", "203.0.113.9"}
os.utime(sniff.BLOCKLIST, (1, 1)); sniff.BLOCKLIST.write_text("other.example\n"); os.utime(sniff.BLOCKLIST, (2, 2))
assert sniff.blocklist() == {"other.example"}
sniff.BLOCKLIST.write_text("evil.example\n203.0.113.9\n2001:db8::1\n"); os.utime(sniff.BLOCKLIST, (3, 3))

# what is worth an alert: a listed host or any name under it, a listed address, a tunnel's long name; real names are left alone
assert "liste noire" in sniff.verdict("evil.example") and "liste noire" in sniff.verdict("a.b.EVIL.example.")
assert sniff.verdict("notevil.example") is None and sniff.verdict("evil.example.com") is None  # a parent domain, not a look-alike
assert "liste noire" in sniff.verdict("", "203.0.113.9") and "liste noire" in sniff.verdict("", "2001:0db8:0:0:0:0:0:1") and sniff.verdict("", "203.0.113.10") is None
assert "tunnel" in sniff.verdict("a" * 41 + ".example.com") and "tunnel" in sniff.verdict(".".join(["abcdefghij"] * 11) + ".com")
for fine in ("this-url-does-not-exist-b1238295-bbc2-44be-8397-4014308a3fc6.invalid", "gateway.icloud.com", "r1---sn-4g5e6nzl.googlevideo.com", "ec2-1-2-3-4.compute-1.amazonaws.com", "_airplay._tcp.local", "",
             ".".join("0123456789abcdef"[i % 16] for i in range(32)) + ".ip6.arpa"):
    assert sniff.verdict(fine) is None, fine

# a tshark line: addresses, DNS question, TLS server name. A DNS line's address is the resolver's and is never checked; a TLS line names its program
alerts, sent = [], []
sniff.on_alert = alerts.append
sniff.security.notify = sent.append
sniff.security.outbound = lambda: [{"name": "nc", "path": "/usr/bin/nc", "ip": "203.0.113.9", "port": 443}]
sniff.line("192.168.1.1\t\twww.evil.example\t\n")
assert alerts == ["Réseau : hôte de la liste noire (logiciels malveillants) : www.evil.example"] and sent == alerts  # DNS: no program known
sniff.line("203.0.113.9\t\t\t\n")
assert alerts[-1] == "Réseau : adresse de la liste noire (logiciels malveillants) : 203.0.113.9 (nc)"
sniff.line("203.0.113.50\t\t\tcdn.evil.example\n")
assert alerts[-1].endswith("cdn.evil.example (programme inconnu)")
before = len(alerts)
sniff.line("203.0.113.9\t\tcalm.example\t\n")  # the resolver's address is not the server's
sniff.line("\t\t\t\n")
assert len(alerts) == before
n = len(alerts)
sniff.line("192.168.1.1\t\twww.evil.example\t\n"); sniff.line("203.0.113.9\t\t\t\n")
assert len(alerts) == n and sniff.state["seen"] == 7  # said once each, and every line counted
sniff.line("192.168.1.1\t\t" + "x" * 50 + ".tunnel.example\t\n")
assert "tunnel" in alerts[-1]
for k in list(sniff._told): sniff._told[k] -= sniff.AGAIN + 1
sniff.line("192.168.1.1\t\twww.evil.example\t\n")
assert len(alerts) == n + 2  # said again after six hours

# the command: the right interface, only the first packets, the fields in the order line() reads them; the capture filter is valid BPF
cmd = sniff.command("en1")
assert cmd[:3] == [sniff.TSHARK, "-i", "en1"] and cmd[cmd.index("-f") + 1] == sniff.FILTER and "-l" in cmd and "-n" in cmd
assert [cmd[i + 1] for i, a in enumerate(cmd) if a == "-e"] == list(sniff.FIELDS)
lib = ctypes.util.find_library("pcap")
if lib:
    class Prog(ctypes.Structure):
        _fields_ = [("len", ctypes.c_uint), ("insns", ctypes.c_void_p)]
    compile_ = lambda f: ctypes.CDLL(lib).pcap_compile_nopcap(65535, 1, ctypes.byref(Prog()), f.encode(), 1, 0xffffffff)
    assert compile_(sniff.FILTER) == 0 and compile_("tcp dst port (((") != 0

# the daily refresh: a stale list is replaced, a fresh one is not asked for again, an empty or failed download changes nothing
class Page:
    def __init__(self, body): self.body = body
    def read(self, n): return self.body

calls = []
def fake(body):
    def open_(url, timeout):
        calls.append(url)
        if isinstance(body, Exception): raise body
        return Page(body)
    return open_
sniff.urllib.request.urlopen = fake(b"# URLhaus\n127.0.0.1\tfresh.example\n127.0.0.1\tFresh2.example\n")
os.utime(sniff.BLOCKLIST, (time.time() - 2 * sniff.DAY,) * 2)
sniff.refresh_blocklist()
assert sniff.BLOCKLIST.read_text() == "fresh.example\nfresh2.example\n" and calls == [sniff.BLOCKLIST_URL]
sniff.refresh_blocklist(); assert len(calls) == 1  # fresh: not downloaded again
for bad in (b"# nothing\n", OSError("offline")):
    os.utime(sniff.BLOCKLIST, (time.time() - 2 * sniff.DAY,) * 2)
    sniff.urllib.request.urlopen = fake(bad); sniff.refresh_blocklist()
    assert sniff.BLOCKLIST.read_text() == "fresh.example\nfresh2.example\n"

# the whole loop with a fake tshark: it reads the lines, and when tshark stops it says why (the missing permission is the usual reason)
fake_tshark = tmp / "tshark"
fake_tshark.write_text(f"#!{sys.executable}\nimport sys\nprint('192.168.1.1\\t\\tfresh.example\\t')\nsys.stdout.flush()\nprint('Capturing on en1\\ntshark: You do not have permission to capture on device en1.\\nPlease check your permissions.\\n0 packets captured', file=sys.stderr)\n")
fake_tshark.chmod(fake_tshark.stat().st_mode | stat.S_IXUSR)
sniff.TSHARK, sniff.interface, sniff.RETRY, sniff.CHECK = str(fake_tshark), lambda: "en1", 0.05, 0.05
import threading
threading.Thread(target=sniff.loop, daemon=True).start()
for _ in range(100):
    if "permission" in sniff.state["detail"] and any("fresh.example" in a for a in alerts):
        break
    time.sleep(0.05)
assert sniff.status()["detail"] == "tshark: You do not have permission to capture on device en1." and sniff.status()["blocklist"] == 2
assert any(a.endswith("fresh.example") for a in alerts)
print("sniff ok")
