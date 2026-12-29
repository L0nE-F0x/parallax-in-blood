"""Variation of Tern to expose name, index, rest-axis and unit mistakes.

This rig contains idle only. Even the binary buffer has no step animation.
"""
import struct

from character import _chunks, encode
from character_mesh import add, mul, qinv, qmul, quat, turn
from . import step


def build():
    doc, tail = _chunks(step.build("Tern", motion=False))
    data = bytearray(tail)
    doc["asset"]["extras"]["attribution"] = "Parallax / original survey suit fixture"
    nodes = doc["nodes"]
    skin = doc["skins"][0]
    accessor = doc["accessors"][skin["inverseBindMatrices"]]
    start = doc["bufferViews"][accessor["bufferView"]]["byteOffset"] + 8
    parents = {j: i for i, n in enumerate(nodes) for j in n.get("children", [])}
    labels = ("Relay", "Root", "Pelvis", "Spine", "Chest", "Head", "LeftUpLeg", "RightUpLeg",
              "LeftLeg", "RightLeg", "Foot.L", "Foot.R", "LeftArm", "RightArm", "LeftForeArm",
              "RightForeArm", "Hand.L", "Hand.R", "Grip.L", "Grip.R")
    nodes[0]["name"] = labels[0]
    nodes[1]["scale"] = [.01]*3
    rotation = {0: quat()}
    position = {0: (0, 0, 0)}
    for i, node in enumerate(skin["joints"]):
        parent = parents[node]
        row = nodes[node]
        row["name"] = "rig:" + labels[node]
        # Preserve the existing idle head track on its original axes.
        rotation[node] = quat() if node in (4, 5) else quat(node*12, node*23, node*37)
        position[node] = add(position[parent], row["translation"])
        row["translation"] = mul(turn(qinv(rotation[parent]), row["translation"]), 100)
        row["rotation"] = qmul(qinv(rotation[parent]), rotation[node])
        # Keep mesh points in metres and bone offsets in centimetres. The
        # new inverse binds undo both the rest rotation and the 0.01 scale.
        inverse = qinv(rotation[node])
        values = []
        for v in ((1, 0, 0), (0, 1, 0), (0, 0, 1), mul(position[node], -1)):
            values.extend((*mul(turn(inverse, v), 100), 0))
        values[15] = 1
        struct.pack_into("<16f", data, start+i*64, *values)

    def swap(index):
        return (index+7) % len(nodes)

    # IDs are file-local. Keep the joint palette order, change every node ID.
    for row in nodes:
        if "children" in row:
            row["children"] = list(map(swap, row["children"]))
    nodes[:] = nodes[-7:] + nodes[:-7]
    doc["scenes"][0]["nodes"] = [swap(0)]
    skin["joints"] = list(map(swap, skin["joints"]))
    skin["skeleton"] = swap(skin["skeleton"])
    for animation in doc["animations"]:
        for channel in animation["channels"]:
            target = channel["target"]
            target["node"] = swap(target["node"])
    return encode(doc, data)
