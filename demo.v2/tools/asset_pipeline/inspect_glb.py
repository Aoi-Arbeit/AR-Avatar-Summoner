import json
import struct
import sys

path = sys.argv[1]
with open(path, "rb") as f:
    magic = f.read(4)
    version = struct.unpack("<I", f.read(4))[0]
    length = struct.unpack("<I", f.read(4))[0]
    chunks = []
    while f.tell() < length:
        chunk_len = struct.unpack("<I", f.read(4))[0]
        chunk_type = f.read(4)
        data = f.read(chunk_len)
        chunks.append((chunk_type, data))

    json_data = json.loads(chunks[0][1].decode("utf-8"))

print(f"{path}: version={version} chunks={len(chunks)}")
# print(json.dumps(json_data, indent=2, ensure_ascii=False)[:4000])
# print meshes
meshes = json_data.get("meshes", [])
print("meshes:", len(meshes))
for m in meshes:
    print(" -", m.get("name"), "primitives:", len(m.get("primitives", [])))
    for p in m.get("primitives", []):
        print("    attrs:", list(p.get("attributes", {}).keys()), "mode", p.get("mode", 4))
    targets = m.get("weights", [])
    if "extras" in m and "targetNames" in m["extras"]:
        print("   targets:", m["extras"]["targetNames"])
    elif "targets" in m:
        print("   targets count:", len(m["targets"]))
