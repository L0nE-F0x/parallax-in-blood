"""VRM, a glTF file with a person in it: what it says about its owner, which way it looks, and what stays out of a game."""
import re


def meta(doc):
    """(version, what the file says about itself) or None."""
    ways = doc.get("extensions") if isinstance(doc, dict) else None
    if not isinstance(ways, dict):
        return None
    for name, version in (("VRMC_vrm", "1.0"), ("VRM", "0")):
        own = ways.get(name)
        if isinstance(own, dict):
            said = own.get("meta")
            return version, said if isinstance(said, dict) else {}
    return None


def rights(doc):
    """The words of the owner in one text, for the record of the model."""
    found = meta(doc)
    if not found:
        return ""
    version, said = found
    plain = lambda v: re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(v)).replace("_", " ").lower()
    rows = [said.get("name") or said.get("title")]
    makers = said.get("authors") if isinstance(said.get("authors"), list) else [said.get("author")]
    makers = [str(m) for m in makers if m]
    rows.append(f"By {', '.join(makers[:6])}" if makers else "")
    rows += [said.get("copyrightInformation"), said.get("thirdPartyLicenses"), said.get("licenseName"), said.get("licenseUrl"), said.get("otherLicenseUrl"), said.get("otherPermissionUrl")]
    for key, words in (("avatarPermission", "Who may use it"), ("allowedUserName", "Who may use it"), ("commercialUsage", "Commercial use"), ("commercialUssageName", "Commercial use"),
                       ("creditNotation", "Credit"), ("modification", "Changes"), ("allowRedistribution", "Passing it on"), ("allowExcessivelyViolentUsage", "Violence"),
                       ("violentUssageName", "Violence"), ("allowExcessivelySexualUsage", "Sexual content"), ("sexualUssageName", "Sexual content"),
                       ("allowPoliticalOrReligiousUsage", "Politics and religion"), ("allowAntisocialOrHateUsage", "Hateful use")):
        if key in said and said[key] not in ("", None):
            rows.append(f"{words}: {('allowed' if said[key] else 'not allowed') if isinstance(said[key], bool) else plain(said[key])}")
    return ". ".join(dict.fromkeys(str(r).strip().rstrip(".") for r in rows if isinstance(r, str) and r.strip()))


BONES = {"hips": "Hips", "spine": "Spine", "chest": "Spine1", "upperChest": "Spine2", "neck": "Neck", "head": "Head",
         **{side.lower() + of: side + to for side in ("Left", "Right") for of, to in (
             ("Shoulder", "Shoulder"), ("UpperArm", "Arm"), ("LowerArm", "ForeArm"), ("Hand", "Hand"), ("UpperLeg", "UpLeg"), ("LowerLeg", "Leg"), ("Foot", "Foot"), ("Toes", "ToeBase"),
             *((finger + part, f"Hand{to}{n}") for finger, to in (("Index", "Index"), ("Middle", "Middle"), ("Ring", "Ring"), ("Little", "Pinky"))
               for n, part in enumerate(("Proximal", "Intermediate", "Distal"), 1)))}}
THUMBS = {"1.0": ("Metacarpal", "Proximal", "Distal"), "0": ("Proximal", "Intermediate", "Distal")}


def usual_names(glb, version, own):
    """Give the joints of the body the names that most movements use, so that a clip of another file fits. Says how many changed."""
    rows, nodes = own.get("humanoid"), glb.list("nodes")
    rows = rows.get("humanBones") if isinstance(rows, dict) else None
    if isinstance(rows, list):
        rows = {str(r.get("bone")): r for r in rows if isinstance(r, dict)}
    if not isinstance(rows, dict):
        return 0
    names = BONES | {f"{side.lower()}Thumb{part}": f"{side}HandThumb{n}" for side in ("Left", "Right") for n, part in enumerate(THUMBS[version], 1)}
    wanted = {r["node"]: names[bone] for bone, r in rows.items() if bone in names and isinstance(r, dict) and type(r.get("node")) is int and 0 <= r["node"] < len(nodes)}
    if len(set(wanted.values())) < len(wanted):
        return 0
    plain = lambda name: re.sub("[^a-z0-9]", "", str(name).lower())
    taken, changed = {plain(name) for name in wanted.values()}, 0
    for i, node in enumerate(nodes):
        if i in wanted:
            changed += node.get("name") != wanted[i]
            node["name"] = wanted[i]
        elif plain(node.get("name", "")) in taken:
            node["name"] = f"{node['name']} other"
    return changed


def settle(glb, found):
    """Turn an old one so that it looks forward, name its joints as movements do, and tell what a game does not take. Says whether the file changed."""
    known = meta(glb.doc)
    if not known:
        return False
    version, _ = known
    own = glb.doc["extensions"].get("VRMC_vrm") or glb.doc["extensions"].get("VRM")
    found.format = "VRM " + version if version == "1.0" else "VRM 0"
    faces = own.get("expressions") if version == "1.0" else own.get("blendShapeMaster")
    if isinstance(faces, dict):
        names = [k for part in ("preset", "custom") if isinstance(faces.get(part), dict) for k in faces[part]] or [
            str(g.get("name")) for g in faces.get("blendShapeGroups") or [] if isinstance(g, dict) and g.get("name")]
        if names:
            found.lost.append(f"{len(names)} faces ({', '.join(re.sub('[^ -~]', '?', n)[:20] for n in names[:5])}{' and more' if len(names) > 5 else ''}). The face keeps its resting look.")
    swing = glb.doc["extensions"].get("VRMC_springBone") if version == "1.0" else own.get("secondaryAnimation")
    rows = (swing.get("springs") if version == "1.0" else swing.get("boneGroups")) if isinstance(swing, dict) else None
    if rows:
        found.lost.append(f"The swinging of hair and clothes ({len(rows)} chains). They move with the body and do not swing by themselves.")
    if any("VRMC_node_constraint" in (n.get("extensions") or {}) for n in glb.list("nodes")):
        found.lost.append("Joints that follow other joints by a rule, such as the twist of the arms. A clip must move them itself.")
    if any("VRMC_materials_mtoon" in (m.get("extensions") or {}) for m in glb.list("materials")) or any(
            "MToon" in str(m.get("shader")) for m in own.get("materialProperties") or [] if isinstance(m, dict)):
        found.lost.append("The drawn look with its outlines and two shades. The colours and pictures came in, and the light of the game falls on them.")
    named = usual_names(glb, version, own)
    if named:
        found.notes.append(f"{named} joints of the body have the names that most movements use, such as LeftArm. Clips for Mixamo skeletons and recordings fit.")
    if version == "1.0":
        return bool(named)
    # Before version 1.0 a person looked the other way.
    scene = glb.list("scenes")[glb.doc.get("scene", 0)] if glb.list("scenes") else None
    if not scene or not scene.get("nodes"):
        return bool(named)
    glb.list("nodes").append({"name": "Front", "rotation": [0.0, 1.0, 0.0, 0.0], "children": scene["nodes"]})
    scene["nodes"] = [len(glb.list("nodes")) - 1]
    found.notes.append("The person looked backwards, as all do in files before VRM 1.0. It looks forwards here.")
    return True
