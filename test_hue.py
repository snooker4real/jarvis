import hue

calls = []
GROUPS = {"81": {"name": "Salon", "type": "Room", "state": {"any_on": True}, "lights": ["3"]},
          "84": {"name": "Chambre à coucher", "type": "Room", "state": {"any_on": False}, "lights": ["2"]},
          "0": {"name": "Tout", "type": "LightGroup", "state": {"any_on": True}, "lights": []}}
LAMPS = {"3": {"state": {"on": True, "bri": 127}}, "2": {"state": {"on": False, "bri": 200}}}  # the lamp is what counts, not the group
hue.api = lambda method, path, body=None: (calls.append((method, path, body)), {"/groups": GROUPS, "/lights": LAMPS}.get(path, {}))[1]
rs = hue.rooms()
assert [r["key"] for r in rs] == ["salon", "chambre"]  # LightGroup is not a room
assert [r["bri"] for r in rs] == [127, 0]  # an off lamp counts as 0
assert [r["id"] for r in hue.pick("éteins la chambre", rs)] == ["84"] and len(hue.pick("allume la lumière", rs)) == 2
assert len(hue.pick("allume partout", rs)) == 2

calls.clear()
assert hue.spoken(("scene", "film"), "mets l'ambiance film") == "Ambiance film / série, partout, monsieur."
assert calls[-1] == ("PUT", "/groups/84/action", hue.SCENES["film"][1]) and calls[-2][1] == "/groups/81/action"  # every room
assert hue.spoken(("scene", "coder"), "ambiance coder au salon") == "Ambiance coder, salon, monsieur." and calls[-1][1] == "/groups/81/action"
assert hue.spoken(("off",), "éteins la lumière") == "Les lumières sont éteintes, monsieur." and [c[1] for c in calls[-2:]] == ["/groups/81/action", "/groups/84/action"]
hue.spoken(("level", 30), "salon à 30%")
assert calls[-1][2] == {"on": True, "bri": 76}
hue.spoken(("level", "-"), "baisse la lumière du salon")  # 127/2.54 = 50% -> 25%
assert calls[-1][2] == {"on": True, "bri": 64}
assert hue.level_state(0) == {"on": False}
hue.apply("84", level=100)
assert calls[-1] == ("PUT", "/groups/84/action", {"on": True, "bri": 254})
try:
    hue.apply("999", on=True)
    raise SystemExit("unknown room accepted")
except ValueError:
    pass
print("hue ok")
