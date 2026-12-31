"""Pictures as files of their own: the maps of a material onto a model of the project, or a flat panel that shows one."""
from array import array
import json
import struct

import adopt_glb
from intake_mesh import box_order, moved, Part, write_mesh
import pictures

check = adopt_glb.check


def gather(beside, lead, options):
    """The maps that belong to the picture `lead` as {role: bytes}, their file names, and is the normal map made for DirectX?"""
    names = {}
    for path in beside.siblings(lead):
        leaf = path.rpartition("/")[2]
        if leaf.rpartition(".")[2].lower() in pictures.SUFFIXES:
            names.setdefault(leaf, path)
    first = lead.rpartition("/")[2]
    names[first] = lead
    found, directx = pictures.family(names, first)
    if options.get("normal"):
        directx = options["normal"] == "directx"
    return {role: beside.get(names[leaf]) for role, leaf in found.items() if role not in pictures.UNUSED}, found, directx


def lead_of(names):
    """The picture of an archive that names the material: a base colour, or else the first with a role."""
    rows = [n for n in sorted(names) if n.rpartition(".")[2].lower() in pictures.SUFFIXES and not n.rpartition("/")[2].startswith(".")]
    for wanted in ("base", "orm", "normal", None):
        for name in rows:
            if wanted is None or pictures.role(name.rpartition("/")[2])[1] == wanted:
                return name
    return None


def panel(wide, high):
    """A flat board of one metre height that shows the picture on both sides, never mirrored."""
    head = json.dumps({"asset": {"version": "2.0", "generator": "Parallax"}, "buffers": [{"byteLength": 4}], "materials": [], "meshes": [],
                                        "nodes": [{"name": "Picture", "mesh": 0}], "scenes": [{"nodes": [0]}], "scene": 0}).encode()
    head += b" " * (-len(head) % 4)
    glb = adopt_glb.Glb(struct.pack("<4sIII4s", b"glTF", 2, 32 + len(head), len(head), b"JSON") + head + struct.pack("<I4sI", 4, b"BIN\0", 0))
    x, z = wide / high / 2, .004
    part = Part(array("f", [-x, 0, z, x, 0, z, x, 1, z, -x, 1, z, x, 0, -z, -x, 0, -z, -x, 1, -z, x, 1, -z]), array("I", [0, 1, 2, 0, 2, 3, 4, 5, 6, 4, 6, 7]),
                array("f", [0, 0, 1] * 4 + [0, 0, -1] * 4), array("f", [0, 1, 1, 1, 1, 0, 0, 0] * 2), None, 0)
    glb.doc["materials"].append({"name": "Picture", "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": .8}})
    write_mesh(glb, [part], "Picture")
    return glb


def drawn_parts(glb):
    """(node, primitive) of everything that is seen."""
    nodes = glb.list("nodes")
    for i in adopt_glb.standing(glb):
        if "mesh" in nodes[i] and not str(nodes[i].get("name", "")).lower().startswith("collision"):
            for part in glb.list("meshes")[nodes[i]["mesh"]]["primitives"]:
                yield i, part


def dress(glb, shop, maps, called, directx, wanted=None, repeat=None):
    """Put the maps on one material, or on all. Returns (names of the materials, notes)."""
    materials, notes, parts = glb.doc.setdefault("materials", []), [], list(drawn_parts(glb))
    used = sorted({part["material"] for _, part in parts if "material" in part})
    names = [str(materials[m].get("name") or f"Material {m + 1}") for m in used]
    if wanted is not None:
        chosen = [m for m, name in zip(used, names) if name.lower() == wanted.lower()]
        check(chosen, f"This model has no material called {wanted}. It has {', '.join(names[:12]) or 'none with a name. Leave material out'}.")
    else:
        chosen = used
        bare = [part for _, part in parts if "material" not in part]
        if bare:
            materials.append({"name": "Surface", "pbrMetallicRoughness": {"metallicFactor": 0.0, "roughnessFactor": .8}})
            for part in bare:
                part["material"] = len(materials) - 1
            chosen = [*chosen, len(materials) - 1]
        if len(names) > 1:
            notes.append(f"The pictures went onto all {len(names)} materials: {', '.join(names[:8])}. Name one with material.")
    slots, roles, have = pictures.surface(shop, maps, directx, lambda role: called.get(role) or pictures.CALLED.get(role, role))
    images, textures = glb.doc.setdefault("images", []), glb.doc.setdefault("textures", [])

    def texture(slot):
        data, mime = slots[slot]
        images.append({"mimeType": mime, "bufferView": glb.add_view(data)})
        textures.append({"source": len(images) - 1})
        return len(textures) - 1
    index = {slot: texture(slot) for slot in slots}
    for m in chosen:
        own = materials[m]
        surface = own.setdefault("pbrMetallicRoughness", {})
        # What the old pictures did to the coordinates belongs to them. The maps of one set lie on each other.
        if "base" in slots:
            surface["baseColorTexture"] = {"index": index["base"]}
            surface["baseColorFactor"] = [1.0, 1.0, 1.0, 1.0]
        if "orm" in slots:
            surface["metallicRoughnessTexture"] = {"index": index["orm"]}
            if have["rough"]:
                surface["roughnessFactor"] = 1.0
            if have["metal"]:
                surface["metallicFactor"] = 1.0
            elif have["rough"] or have["ao"]:
                surface["metallicFactor"] = 0.0
            if have["ao"]:
                own["occlusionTexture"] = {"index": index["orm"]}
            else:
                own.pop("occlusionTexture", None)
        if "normal" in slots:
            own["normalTexture"] = {"index": index["normal"]}
        if "glow" in slots:
            own["emissiveTexture"], own["emissiveFactor"] = {"index": index["glow"]}, [1.0, 1.0, 1.0]
        if "base" in slots:
            own.pop("alphaMode", None)
    spread(glb, parts, set(chosen), repeat, notes)
    notes += shop.notes
    return [str(materials[m].get("name") or f"Material {m + 1}") for m in chosen], roles, notes


def spread(glb, parts, chosen, repeat, notes):
    """Coordinates for parts that have none, and `repeat` times the picture on the others."""
    place, size, made, done = adopt_glb.standing(glb), adopt_glb.bounds(glb), 0, set()
    largest = max(b - a for a, b in zip(*size[:2])) if size else 1.0
    metre = (min(1.0, largest) if largest > 0 else 1.0) / (repeat or 1)
    for node, part in parts:
        row = part["attributes"]
        if part.get("material") not in chosen or id(part) in done:
            continue
        done.add(id(part))
        if "TEXCOORD_0" in row:
            if repeat:
                row["TEXCOORD_0"] = glb.add_accessor(array("f", [v * repeat for v in glb.values(row["TEXCOORD_0"])[0]]), "VEC2")
            continue
        check(glb.doc.get("asset", {}).get("generator") != "Parallax Pose 1", "This posed model has no texture coordinates. Put the pictures on the model that it came from.")
        points, corners = glb.values(row["POSITION"])[0], array("I", glb.values(part["indices"])[0])
        stands = moved(Part(array("f", points), corners, None, None, None, 0), place[node]) if "skin" not in glb.list("nodes")[node] else Part(points, corners, None, None, None, 0)
        order, uv, corners = box_order(stands.p, corners, metre)
        for name, at in list(row.items()):
            values, lanes = glb.values(at)
            shape = glb.list("accessors")[at]["type"]
            row[name] = glb.add_accessor(array(values.typecode, [x for v in order for x in values[v * lanes:v * lanes + lanes]]), shape)
        row["TEXCOORD_0"], part["indices"] = glb.add_accessor(uv, "VEC2"), glb.add_accessor(corners, "SCALAR")
        made += 1
    if made:
        notes.append(f"The model had no texture coordinates. The pictures lie on it from six sides, {metre:.3g} m for one picture. repeat makes them smaller.")


def work(home, beside, lead, onto, shop, options):
    """(GLB, facts, changed, left out) for a picture."""
    maps, called, directx = gather(beside, lead, options)
    lost = [f"{called[role]}: {'players have no relief from a height map' if role == 'height' else 'players take roughness and metal instead of specular'}." for role in pictures.UNUSED if role in called]
    check(maps, f"{lead.rpartition('/')[2]} is a {pictures.CALLED.get(pictures.role(lead)[1])} map, and the players do not use these. Give its base colour, normals or roughness.")
    notes = []
    if onto is None:
        check(not options.get("material"), "Say which model has this material: give slot or replace_model.")
        role = "base" if "base" in maps else next(iter(maps))
        alone, kind, _ = pictures.role(lead.rpartition("/")[2])
        if role != "base" and not alone and kind in maps:    # Glow.exr or Metal.png: a word, and no map of anything.
            maps, called, role, directx = {"base": maps[kind]}, {"base": called[kind]}, "base", False
        check(role == "base", f"{called[role]} holds {pictures.CALLED[role]}. Name the model that it belongs to with replace_model or slot.")
        facts = shop.put(maps["base"], called["base"])[1]
        glb = panel(facts["width"], facts["height"])
        notes.append("Without a model to put it on, the picture is a flat board of 1 m height, seen from both sides. To put it on a model, give replace_model or slot.")
    else:
        glb = adopt_glb.Glb(onto)
    chosen, roles, more = dress(glb, shop, maps, called, directx, options.get("material"), options.get("repeat"))
    if "normal" in maps:
        notes.append("The normal map was made for DirectX. Its green channel is turned now." if directx else
                     "The normal map counts as OpenGL. If bumps look like dents, import again with normal=directx.")
    kinds = pictures.known(maps.get("base") or next(iter(maps.values())))
    size = {"size_m": [round(facts["width"] / facts["height"], 4), 1.0, 0.0]} if onto is None else {}
    return glb.pack(), {"format": str(kinds).upper(), **size, "materials": chosen[:16], "maps": {pictures.CALLED[r]: called[r] for r in roles}}, notes + more, lost
