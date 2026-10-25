import ipaddress
import json

import network
from network import fix_mac, parse_arp, vendor

net = ipaddress.ip_network("192.168.1.0/24")
ARP = """livebox.home (192.168.1.1) at 18:df:26:cb:d:b0 on en1 ifscope [ethernet]
ecb5fabe390f.home (192.168.1.10) at ec:b5:fa:be:39:f on en1 ifscope [ethernet]
iphone.home (192.168.1.18) at 1e:1d:f3:31:47:5e on en1 ifscope [ethernet]
? (192.168.1.155) at (incomplete) on en1 ifscope [ethernet]
? (192.168.1.255) at ff:ff:ff:ff:ff:ff on en1 ifscope [ethernet]
mdns.mcast.net (224.0.0.251) at 1:0:5e:0:0:fb on en1 ifscope permanent [ethernet]
other.lan (10.0.0.5) at aa:bb:cc:dd:ee:ff on en0 ifscope [ethernet]
"""

# arp's output: MACs padded, names cleaned; unanswered, broadcast, multicast and foreign-subnet lines dropped
got = parse_arp(ARP, net)
assert sorted(got) == ["192.168.1.1", "192.168.1.10", "192.168.1.18"]
assert got["192.168.1.1"] == {"ip": "192.168.1.1", "name": "livebox", "mac": "18:df:26:cb:0d:b0"}
assert got["192.168.1.10"]["name"] == "" and got["192.168.1.10"]["mac"] == "ec:b5:fa:be:39:0f"  # a hostname that is only the MAC is no name
assert fix_mac("1:0:5E:0:0:fb") == "01:00:5e:00:00:fb"

# vendors: a phone's private address says nothing; real prefixes come from the IEEE table
assert vendor("1e:1d:f3:31:47:5e") == "adresse privée" and vendor("") == ""
assert vendor("b8:27:eb:00:00:01") == "Raspberry Pi" and vendor("ec:b5:fa:be:39:0f") == "Philips Hue (Signify)"
assert vendor("00:00:00:00:00:00") == "" and len(network.OUI) > 5000

# the subnet comes from the default interface; a wide mask is cut to a /24, a narrow one is kept; a redacted MAC is dropped
ROUTE = "   route to: default\n    gateway: 192.168.1.1\n  interface: en1\n"
def fake(mask, ether="3a:60:42:0f:0e:be"):
    return lambda *cmd, **k: ROUTE if cmd[0] == "route" else f"en1: flags=8863\n\tether {ether}\n\tinet 192.168.1.22 netmask {mask} broadcast 192.168.1.255\n"
network.sh = fake("0xffffff00")
assert network.subnet() == (net, "192.168.1.22", "192.168.1.1", "3a:60:42:0f:0e:be")
network.sh = fake("0xffff0000"); assert network.subnet()[0] == net  # never sweep a /16
network.sh = fake("0xfffffff0"); assert network.subnet()[0] == ipaddress.ip_network("192.168.1.16/28")
network.sh = fake("0xffffff00", "02:00:00:00:00:00"); assert network.subnet()[3] == ""

# the sweep pings every other address once and keeps those that answered
asked = []
alive = network.sweep(net, "192.168.1.22", ping=lambda ip: asked.append(ip) or ip in ("192.168.1.1", "192.168.1.11"))
assert len(asked) == 253 == len(set(asked)) and "192.168.1.22" not in asked and "192.168.1.255" not in asked and alive == {"192.168.1.1", "192.168.1.11"}

# a whole scan: pings and DNS give the devices, ARP (when readable) adds MACs, Jarvis' own names win, sorted by address
real_tailnet = network.tailnet
network.sh = lambda *cmd, **k: ROUTE if cmd[0] == "route" else ARP if cmd[0] == "arp" else "en1:\n\tether 02:00:00:00:00:00\n\tinet 192.168.1.22 netmask 0xffffff00\n"
network.ping = lambda ip: ip in ("192.168.1.9", "192.168.1.11")
network.sweep = lambda n, own, ping=network.ping: {"192.168.1.9", "192.168.1.11"}
network.lookup = lambda ip: {"192.168.1.11": "samsung", "192.168.1.9": "frigo"}.get(ip, "")
network.labels = lambda: {"192.168.1.11": "Télé Samsung", "192.168.1.10": "Pont Hue", "192.168.1.13": "Apple TV 4K", "10.9.9.9": "Ailleurs"}
network.tailnet = lambda: []
res = network._scan()
assert [d["ip"] for d in res["devices"]] == ["192.168.1.1", "192.168.1.9", "192.168.1.10", "192.168.1.11", "192.168.1.13", "192.168.1.18", "192.168.1.22"]  # 9 before 10: numeric order
by = {d["ip"]: d for d in res["devices"]}
assert by["192.168.1.1"]["label"] == "Box" and by["192.168.1.1"]["mac"] == "18:df:26:cb:0d:b0" and by["192.168.1.22"]["label"] == "Ce Mac" and by["192.168.1.22"]["mac"] == ""
assert by["192.168.1.11"]["label"] == "Télé Samsung" and by["192.168.1.11"]["name"] == "samsung" and by["192.168.1.11"]["known"]
assert by["192.168.1.9"]["name"] == "frigo" and not by["192.168.1.9"]["known"] and by["192.168.1.10"]["label"] == "Pont Hue" and by["192.168.1.18"]["vendor"] == "adresse privée"
assert res["subnet"] == "192.168.1.0/24"
assert by["192.168.1.13"]["online"] is False and by["192.168.1.13"]["label"] == "Apple TV 4K" and by["192.168.1.11"]["online"]  # asleep, but still listed
assert all(d["ip"] != "10.9.9.9" for d in res["devices"])  # a known address outside this network is not ours to list

# the scan is cached 45 minutes, a forced one is not repeated within 10 s, and a failure never raises nor erases the last good list
clock, calls = [1000.0], []
network.now = lambda: clock[0]
network._scan = lambda: calls.append(1) or {"scanned": 0, "subnet": "", "devices": [], "tailnet": []}
network._cache.update(t=0.0, data=None)
network.scan(); network.scan()
assert len(calls) == 1
clock[0] += 44 * 60; network.scan(); assert len(calls) == 1  # still fresh
clock[0] += 2 * 60; network.scan(); assert len(calls) == 2  # older than 45 minutes
network.scan(force=True); assert len(calls) == 2  # asked again at once: the answer we have
clock[0] += 11; network.scan(force=True); assert len(calls) == 3
good = network._cache["data"]
network._scan = lambda: (_ for _ in ()).throw(OSError("no route"))
clock[0] += 3600
assert network.scan() is good  # the last good list stays
network._cache.update(t=0.0, data=None)
r = network.scan()
assert r["devices"] == [] and "no route" in r["error"] and network._cache["data"] is None  # reported, and the next call tries again

# tailnet: peers with their first IPv4, online first; no CLI, no list
TS = {"Self": {"HostName": "mac", "TailscaleIPs": ["100.90.1.1", "fd7a::1"], "OS": "macOS", "Online": True},
      "Peer": {"a": {"HostName": "phone", "TailscaleIPs": ["100.84.1.2"], "OS": "iOS", "Online": True}, "b": {"HostName": "old-vps", "TailscaleIPs": ["100.104.1.3"], "OS": "linux", "Online": False}, "c": {"HostName": "no-ip", "TailscaleIPs": []}}}
network.sh = lambda *cmd, **k: json.dumps(TS)
t = real_tailnet()
assert [(p["name"], p["ip"], p["online"]) for p in t] == [("mac", "100.90.1.1", True), ("phone", "100.84.1.2", True), ("old-vps", "100.104.1.3", False)] and t[0]["self"]
network.sh = lambda *cmd, **k: (_ for _ in ()).throw(FileNotFoundError())
assert real_tailnet() == []

# what Jarvis says
dev = lambda ip, name="", label="", known=False, vendor="", online=True: {"ip": ip, "name": name, "label": label, "known": known, "vendor": vendor, "mac": "", "online": online}
res = {"devices": [dev("192.168.1.1", "livebox", "Box", True), dev("192.168.1.11", "samsung", "Télé Samsung", True), dev("192.168.1.15", "iphone-1"), dev("192.168.1.18", "iphone"), dev("192.168.1.30"), dev("192.168.1.13", label="Apple TV 4K", known=True, online=False)]}
assert network.spoken(res) == "Je vois 5 appareils sur le réseau : Box, Télé Samsung, iphone-1, iphone, et 1 autre. Ne répond pas : Apple TV 4K, monsieur."
assert "aucun appareil" in network.spoken({"devices": []})
assert network.spoken_ip(res, "la télé") == "Télé Samsung est en 192 point 168 point 1 point 11, monsieur."
assert network.spoken_ip(res, "iphone").count(" est en ") == 2  # two phones: both are said, never a guess
assert network.spoken_ip(res, "apple tv") == "Apple TV 4K est en 192 point 168 point 1 point 13 mais ne répond pas, monsieur."
assert "Box est en 192 point 168 point 1 point 1," in network.spoken_ip(res, "livebox") and "ne trouve pas" in network.spoken_ip(res, "frigo")
print("network ok")
