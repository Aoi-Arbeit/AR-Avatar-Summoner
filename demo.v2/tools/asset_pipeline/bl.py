"""Blender (bpy) helpers: objects, armature, materials, baking, export."""
from __future__ import annotations

import math
import os

import bpy
import bmesh
import numpy as np
from mathutils import Matrix, Quaternion, Vector


# ----------------------------------------------------------------- scene
def reset_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = 16
    return sc


def select_only(objs):
    for o in list(bpy.context.view_layer.objects):
        if o is not None:
            o.select_set(False)
    for o in objs:
        o.select_set(True)
    bpy.context.view_layer.objects.active = objs[0]


def link(obj):
    bpy.context.scene.collection.objects.link(obj)
    return obj


# ----------------------------------------------------------------- armature
def build_armature(bones: dict, name="Armature"):
    arm = bpy.data.armatures.new(name)
    obj = link(bpy.data.objects.new(name, arm))
    select_only([obj])
    bpy.ops.object.mode_set(mode="EDIT")
    eb = arm.edit_bones
    for bn, b in bones.items():
        e = eb.new(bn)
        e.head = Vector(b["head"])
        e.tail = Vector(b["tail"])
        e.roll = b["roll"]
    for bn, b in bones.items():
        if b["parent"]:
            eb[bn].parent = eb[b["parent"]]
            eb[bn].use_connect = bool(b.get("connect")) and (eb[bn].head - eb[b["parent"]].tail).length < 1e-4
    bpy.ops.object.mode_set(mode="OBJECT")
    for pb in obj.pose.bones:
        pb.rotation_mode = "QUATERNION"
    return obj


# ----------------------------------------------------------------- mesh
def _orient_faces(verts, faces, normals, uvs, extra):
    """Flip faces whose winding disagrees with the supplied vertex normals."""
    V = np.asarray(verts)
    N = np.asarray(normals)
    out_f, out_uv = [], []
    out_ex = {k: [] for k in (extra or {})}
    flipped = 0
    for i, f in enumerate(faces):
        p = V[list(f)]
        nrm = np.zeros(3)
        for k in range(len(f)):
            a, b = p[k], p[(k + 1) % len(f)]
            nrm += np.cross(a, b)
        rev = nrm.dot(N[list(f)].sum(0)) < 0
        if rev:
            flipped += 1
        out_f.append(tuple(reversed(f)) if rev else tuple(f))
        if uvs is not None:
            out_uv.append(list(reversed(uvs[i])) if rev else list(uvs[i]))
        for k in out_ex:
            out_ex[k].append(list(reversed(extra[k][i])) if rev else list(extra[k][i]))
    if flipped:
        print(f"    [orient] flipped {flipped}/{len(faces)} faces")
    return out_f, (out_uv if uvs is not None else None), (out_ex if extra else extra)


def make_mesh(name, verts, faces, face_mats, materials, uv_per_corner=None,
              extra_uv=None, weights=None, normals=None, colors=None, armature=None):
    """faces: list[tuple[int]]; face_mats: list[str]; materials: dict name->bpy material.
    uv_per_corner: list[list[(u,v)]] aligned with faces. extra_uv: {name: same}
    weights: dict bone -> (N,) float array.  normals: (N,3) for custom split normals."""
    if normals is not None:
        faces, uv_per_corner, extra_uv = _orient_faces(verts, faces, normals, uv_per_corner, extra_uv)
    me = bpy.data.meshes.new(name)
    me.from_pydata([tuple(map(float, v)) for v in verts], [], [tuple(f) for f in faces])
    me.validate(clean_customdata=False)
    mat_names = []
    for m in face_mats:
        if m not in mat_names:
            mat_names.append(m)
    for m in mat_names:
        me.materials.append(materials[m])
    idx = {m: i for i, m in enumerate(mat_names)}
    me.polygons.foreach_set("material_index", [idx[m] for m in face_mats])
    me.polygons.foreach_set("use_smooth", [True] * len(faces))

    def _set_uv(layer_name, per_corner):
        uvl = me.uv_layers.new(name=layer_name)
        flat = []
        for f, uvs in zip(faces, per_corner):
            for uv in uvs:
                flat.extend((float(uv[0]), float(uv[1])))
        uvl.data.foreach_set("uv", flat)
        return uvl

    if uv_per_corner is not None:
        _set_uv("UVMap", uv_per_corner)
    if extra_uv:
        for k, v in extra_uv.items():
            _set_uv(k, v)
    if me.uv_layers:
        me.uv_layers.active_index = 0
        me.uv_layers[0].active_render = True
    if normals is not None:
        n = np.asarray(normals, dtype=np.float64)
        n /= np.linalg.norm(n, axis=1, keepdims=True) + 1e-12
        me.normals_split_custom_set_from_vertices([tuple(x) for x in n])
    if colors is not None:
        ca = me.color_attributes.new("Col", "FLOAT_COLOR", "POINT")
        c = np.ones((len(verts), 4), np.float32)
        c[:, :3] = colors
        ca.data.foreach_set("color", c.ravel())
    obj = link(bpy.data.objects.new(name, me))
    if weights:
        for bn, w in weights.items():
            nz = np.nonzero(w > 1e-4)[0]
            if len(nz) == 0:
                continue
            vg = obj.vertex_groups.new(name=bn)
            for i in nz:
                vg.add([int(i)], float(w[i]), "REPLACE")
    if armature is not None:
        obj.parent = armature
        mod = obj.modifiers.new("Armature", "ARMATURE")
        mod.object = armature
    return obj


# ----------------------------------------------------------------- materials
def _img_node(nt, img, label, uv_map=None, non_color=False, x=-600, y=0):
    n = nt.nodes.new("ShaderNodeTexImage")
    n.image = img
    n.label = label
    n.location = (x, y)
    if non_color:
        img.colorspace_settings.name = "Non-Color"
    if uv_map:
        uv = nt.nodes.new("ShaderNodeUVMap")
        uv.uv_map = uv_map
        uv.location = (x - 250, y)
        nt.links.new(uv.outputs[0], n.inputs[0])
    return n


def pbr_material(name, base_color=(1, 1, 1), albedo=None, normal=None, normal_strength=1.0,
                 roughness=0.6, roughness_img=None, metallic=0.0, alpha=1.0, alpha_from_albedo=False,
                 specular=0.5, coat=0.0, sheen=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = (*base_color, 1.0)
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    if coat and "Coat Weight" in bsdf.inputs:
        bsdf.inputs["Coat Weight"].default_value = coat
        bsdf.inputs["Coat Roughness"].default_value = 0.08
    if sheen and "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = sheen
    if albedo is not None:
        tn = _img_node(nt, albedo, "albedo", x=-700, y=300)
        if base_color != (1, 1, 1):
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.blend_type = "MULTIPLY"
            mix.inputs["Factor"].default_value = 1.0
            mix.inputs[7].default_value = (*base_color, 1)
            nt.links.new(tn.outputs["Color"], mix.inputs[6])
            nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])
        else:
            nt.links.new(tn.outputs["Color"], bsdf.inputs["Base Color"])
        if alpha_from_albedo:
            nt.links.new(tn.outputs["Alpha"], bsdf.inputs["Alpha"])
    if normal is not None:
        tn = _img_node(nt, normal, "normal", non_color=True, x=-700, y=-300)
        nm = nt.nodes.new("ShaderNodeNormalMap")
        nm.inputs["Strength"].default_value = normal_strength
        nm.location = (-300, -300)
        nt.links.new(tn.outputs["Color"], nm.inputs["Color"])
        nt.links.new(nm.outputs["Normal"], bsdf.inputs["Normal"])
    if roughness_img is not None:
        tn = _img_node(nt, roughness_img, "rough", non_color=True, x=-700, y=0)
        sep = nt.nodes.new("ShaderNodeSeparateColor")
        nt.links.new(tn.outputs["Color"], sep.inputs[0])
        nt.links.new(sep.outputs[1], bsdf.inputs["Roughness"])   # G channel (glTF ORM)
    if alpha < 1.0:
        bsdf.inputs["Alpha"].default_value = alpha
    if alpha < 1.0 or alpha_from_albedo:
        try:
            m.surface_render_method = "BLENDED"
        except Exception:
            m.blend_method = "BLEND"
    return m


def image_from_array(name, arr, alpha=False):
    """arr float HxWx(3|4) in display space, row 0 = top."""
    h, w = arr.shape[:2]
    img = bpy.data.images.new(name, w, h, alpha=alpha)
    rgba = np.ones((h, w, 4), np.float32)
    rgba[..., : arr.shape[2]] = arr
    img.pixels.foreach_set(np.flipud(rgba).ravel())
    img.pack()
    return img


def image_from_u8(name, arr8):
    return image_from_array(name, arr8.astype(np.float32) / 255.0, alpha=arr8.shape[2] == 4)


# ----------------------------------------------------------------- baking
def bake_emit(obj, shader_builder, img, uv_name="UVMap", samples=1):
    """Temporarily replace all materials of obj with emission shader (built by shader_builder(nt) -> socket)
    and bake into img."""
    sc = bpy.context.scene
    sc.cycles.samples = samples
    m = bpy.data.materials.new("__bake_emit")
    m.use_nodes = True
    nt = m.node_tree
    for n in list(nt.nodes):
        nt.nodes.remove(n)
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    em = nt.nodes.new("ShaderNodeEmission")
    nt.links.new(shader_builder(nt), em.inputs["Color"])
    nt.links.new(em.outputs[0], out.inputs[0])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = img
    nt.nodes.active = tn
    saved = [s.material for s in obj.material_slots]
    for s in obj.material_slots:
        s.material = m
    if not obj.material_slots:
        obj.data.materials.append(m)
    obj.data.uv_layers[uv_name].active = True
    select_only([obj])
    bpy.ops.object.bake(type="EMIT", margin=16, use_clear=False)
    for s, mm in zip(obj.material_slots, saved):
        s.material = mm
    bpy.data.materials.remove(m)


def bake_normal(obj, height_builder, img, strength, uv_name="UVMap", samples=4):
    sc = bpy.context.scene
    sc.cycles.samples = samples
    m = bpy.data.materials.new("__bake_n")
    m.use_nodes = True
    nt = m.node_tree
    bsdf = nt.nodes.get("Principled BSDF")
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = strength
    bump.inputs["Distance"].default_value = 0.001
    nt.links.new(height_builder(nt), bump.inputs["Height"])
    nt.links.new(bump.outputs[0], bsdf.inputs["Normal"])
    tn = nt.nodes.new("ShaderNodeTexImage")
    tn.image = img
    nt.nodes.active = tn
    saved = [s.material for s in obj.material_slots]
    for s in obj.material_slots:
        s.material = m
    obj.data.uv_layers[uv_name].active = True
    select_only([obj])
    bpy.ops.object.bake(type="NORMAL", normal_space="TANGENT", margin=16, use_clear=False)
    for s, mm in zip(obj.material_slots, saved):
        s.material = mm
    bpy.data.materials.remove(m)


def bake_vertex_ao(obj, others=(), samples=48, distance=0.12):
    """AO into the active colour attribute of obj (others contribute occlusion)."""
    sc = bpy.context.scene
    sc.cycles.samples = samples
    sc.world = sc.world or bpy.data.worlds.new("W")
    sc.world.light_settings.distance = distance
    me = obj.data
    if "AO" not in me.color_attributes:
        me.color_attributes.new("AO", "FLOAT_COLOR", "POINT")
    me.color_attributes.active_color = me.color_attributes["AO"]
    hidden = []
    for o in list(bpy.data.objects):
        if o is not None and o.type == "MESH" and o is not obj and o not in others:
            if not o.hide_render:
                hidden.append(o)
                o.hide_render = True
    select_only([obj])
    sc.render.bake.target = "VERTEX_COLORS"
    bpy.ops.object.bake(type="AO", use_clear=True)
    sc.render.bake.target = "IMAGE_TEXTURES"
    for o in hidden:
        o.hide_render = False
    ca = me.color_attributes["AO"]
    c = np.zeros(len(me.vertices) * 4, np.float32)
    ca.data.foreach_get("color", c)
    return c.reshape(-1, 4)[:, 0].copy()


# ----------------------------------------------------------------- uv helpers
def smart_uv_faces(obj, face_mask, scale_m=0.05, uv_name="UVMap", angle=50):
    """Smart-project the faces in face_mask, then scale so 1 UV unit == scale_m meters."""
    select_only([obj])
    me = obj.data
    me.uv_layers[uv_name].active = True
    bpy.ops.object.mode_set(mode="EDIT")
    bm = bmesh.from_edit_mesh(me)
    bm.faces.ensure_lookup_table()
    for f in bm.faces:
        f.select = bool(face_mask[f.index])
    bmesh.update_edit_mesh(me)
    bpy.ops.uv.smart_project(angle_limit=math.radians(angle), island_margin=0.0, area_weight=0.0,
                             correct_aspect=True, scale_to_bounds=False)
    bm = bmesh.from_edit_mesh(me)
    uvl = bm.loops.layers.uv[uv_name]
    # rescale islands to world size: compute total 3D area vs uv area of selection
    a3 = auv = 0.0
    for f in bm.faces:
        if not f.select:
            continue
        a3 += f.calc_area()
        uvs = [l[uvl].uv for l in f.loops]
        s = 0.0
        for i in range(len(uvs)):
            x1, y1 = uvs[i]
            x2, y2 = uvs[(i + 1) % len(uvs)]
            s += x1 * y2 - x2 * y1
        auv += abs(s) * 0.5
    k = math.sqrt(a3 / max(auv, 1e-12)) / scale_m
    for f in bm.faces:
        if f.select:
            for l in f.loops:
                l[uvl].uv = l[uvl].uv * k
    bmesh.update_edit_mesh(me)
    bpy.ops.object.mode_set(mode="OBJECT")


# ----------------------------------------------------------------- animation
def bone_world_rot_to_local(arm_obj, bone_name, axis, angle_deg):
    """Quaternion (bone-local) that rotates bone around an armature-space axis."""
    b = arm_obj.data.bones[bone_name]
    B = b.matrix_local.to_3x3().normalized()
    q_world = Quaternion(Vector(axis).normalized(), math.radians(angle_deg))
    m = B.inverted() @ q_world.to_matrix() @ B
    return m.to_quaternion()


def keyframe_pose(arm_obj, action, frame, rots: dict, hips_loc=None):
    """rots: bone -> list of (axis, deg) applied in order (armature space).
    axis "twist" = the bone's own rest direction (head → tail), e.g. turning the forearm / wrist."""
    for pb in arm_obj.pose.bones:
        q = Quaternion()
        for axis, deg in rots.get(pb.name, []):
            if axis == "twist":
                axis = tuple(arm_obj.data.bones[pb.name].vector)
            q = bone_world_rot_to_local(arm_obj, pb.name, axis, deg) @ q
        pb.rotation_quaternion = q
        pb.keyframe_insert("rotation_quaternion", frame=frame)
        if pb.parent is None:
            loc = Vector((0, 0, 0))
            if hips_loc is not None:
                # convert armature-space offset to bone local
                B = pb.bone.matrix_local.to_3x3().normalized()
                loc = B.inverted() @ Vector(hips_loc)
            pb.location = loc
            pb.keyframe_insert("location", frame=frame)


# ----------------------------------------------------------------- export
def export_glb(path, objs, animations=False, draco=True, export_morph=False):
    select_only(objs)
    kw = dict(filepath=path, export_format="GLB", use_selection=True,
              export_animations=animations, export_skins=True, export_morph=export_morph,
              export_image_format="WEBP", export_image_quality=88,
              export_vertex_color="ACTIVE", export_all_vertex_colors=False,
              export_yup=True, export_apply=False, export_cameras=False, export_lights=False,
              export_def_bones=False, export_leaf_bone=False, export_rest_position_armature=True,
              export_reset_pose_bones=True, export_extras=True)
    if animations:
        kw.update(export_animation_mode="ACTIONS", export_force_sampling=True, export_optimize_animation_size=True)
    if draco:
        kw.update(export_draco_mesh_compression_enable=True, export_draco_mesh_compression_level=7,
                  export_draco_position_quantization=14, export_draco_normal_quantization=10,
                  export_draco_texcoord_quantization=12, export_draco_color_quantization=8,
                  export_draco_generic_quantization=12)
    bpy.ops.export_scene.gltf(**kw)
