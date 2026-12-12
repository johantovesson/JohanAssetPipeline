import bpy
import colorsys
import math

from bpy.app.handlers import persistent
from mathutils import Matrix, Vector

from . import animation_sets
from . import defaults
from . import equipment
from . import rig
from . import trails


ORIGIN_NAME = "PROJECTILE_ORIGIN"
DIRECTION_NAME = "PROJECTILE_DIRECTION"
ARC_START_NAME = "ARC_START"
ARC_END_NAME = "ARC_END"
ARC_OUTER_NAME = "ARC_OUTER_APEX"
ARC_INNER_NAME = "ARC_INNER_APEX"
ROLE_PROP = "johan_release_marker_role"
ROOT_PROP = "johan_release_marker_root"
ROLE_ORIGIN = "ORIGIN"
ROLE_DIRECTION = "DIRECTION"
ROLE_ARC_START = "ARC_START"
ROLE_ARC_END = "ARC_END"
ROLE_ARC_OUTER = "ARC_OUTER"
ROLE_ARC_INNER = "ARC_INNER"
MATERIAL_NAME = "__JOHAN_RELEASE_MATERIAL"
COLOR_ATTRIBUTE = "ReleaseColor"
STRENGTH_ATTRIBUTE = "ReleaseStrength"
PREVIEW_COLLECTION_NAME = "__JOHAN_RELEASE_PREVIEW"
FIREBALL_MATERIAL_NAME = "Johan Fireball Release"
_preview_frames = {}
_preview_update_running = False


def get_marker(root, role):
    expected = {
        ROLE_ORIGIN: ORIGIN_NAME,
        ROLE_DIRECTION: DIRECTION_NAME,
        ROLE_ARC_START: ARC_START_NAME,
        ROLE_ARC_END: ARC_END_NAME,
        ROLE_ARC_OUTER: ARC_OUTER_NAME,
        ROLE_ARC_INNER: ARC_INNER_NAME,
    }[role]

    for obj in root.children_recursive:
        if obj.type == 'EMPTY' and obj.get(ROLE_PROP, "") == role:
            return obj

    for obj in root.children_recursive:
        if obj.type == 'EMPTY' and obj.name.startswith(expected):
            obj[ROLE_PROP] = role
            obj[ROOT_PROP] = root.name
            return obj

    return None


def get_marker_pairs():
    pairs = []

    for root_name in (equipment.RIGHT_ROOT_NAME, equipment.LEFT_ROOT_NAME):
        root = bpy.data.objects.get(root_name)

        if not root:
            continue

        origin = get_marker(root, ROLE_ORIGIN)
        direction = get_marker(root, ROLE_DIRECTION)

        if origin and direction:
            pairs.append((
                root,
                origin,
                direction,
                get_marker(root, ROLE_ARC_START),
                get_marker(root, ROLE_ARC_END),
                get_marker(root, ROLE_ARC_OUTER),
                get_marker(root, ROLE_ARC_INNER),
            ))

    return pairs


def settings_from_mapping(mapping, prefix=""):
    get = lambda name: getattr(mapping, prefix + name)
    shader_mode = get("release_shader_mode")

    return {
        "shape": get("release_effect_shape"),
        "reversed_cone": get("release_cone_reversed"),
        "frame": int(get("release_effect_frame")),
        "duration": int(get("release_effect_duration")),
        "color": tuple(get("release_effect_color")),
        "brightness": get("release_effect_brightness"),
        "arc_thickness": get("release_arc_thickness"),
        "emit_light": bool(get("release_emit_light")),
        "size": get("release_effect_size"),
        "size_start": get("release_effect_size_start"),
        "size_end": get("release_effect_size_end"),
        "cone_length": get("release_cone_length"),
        "length_start": get("release_cone_length_start"),
        "length_end": get("release_cone_length_end"),
        "peak": get("release_effect_peak"),
        "cone_radius": get("release_cone_radius"),
        "cone_radius_2": get("release_cone_radius_2"),
        "cone_curve": get("release_cone_curve"),
        "cone_base_roundness": get("release_cone_base_roundness"),
        "energy_palette": get("release_energy_palette"),
        "custom_material": (
            get("release_custom_material")
            if shader_mode == 'CUSTOM'
            else None
        ),
    }


def get_release_jobs(mapping):
    if not mapping:
        return []

    pairs = {
        pair[0].name: pair
        for pair in get_marker_pairs()
    }
    right = pairs.get(equipment.RIGHT_ROOT_NAME)
    left = pairs.get(equipment.LEFT_ROOT_NAME)
    jobs = []

    def make_job(hand, pair, settings):
        if settings["shape"] == 'ARC' and any(
            marker is None for marker in pair[3:7]
        ):
            raise RuntimeError(
                f"{pair[0].name} needs four Arc markers. Use "
                f"'{hand.title()} Release > Create / Select Markers'."
            )
        return {
            "hand": hand,
            "pair": pair,
            "settings": settings,
        }

    if mapping.release_effect_enabled:
        if right:
            jobs.append(make_job(
                "RIGHT", right, settings_from_mapping(mapping)
            ))
        elif left and not mapping.left_release_effect_enabled:
            # Compatibility for existing bow files created before separate
            # right/left release settings existed.
            jobs.append(make_job(
                "LEFT (legacy)", left, settings_from_mapping(mapping)
            ))

    if mapping.left_release_effect_enabled and left:
        jobs.append(make_job(
            "LEFT", left, settings_from_mapping(mapping, "left_")
        ))

    return jobs


def create_marker(root, name, role, position):
    marker = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(marker)
    marker.empty_display_type = (
        'ARROWS'
        if role == ROLE_DIRECTION
        else 'SPHERE'
    )
    marker.empty_display_size = 0.06
    marker.show_in_front = True
    marker.hide_render = True
    marker.parent = root
    marker.matrix_parent_inverse = Matrix.Identity(4)
    marker.location = position
    marker[ROLE_PROP] = role
    marker[ROOT_PROP] = root.name
    return marker


def create_or_select_markers(root_name):
    root = bpy.data.objects.get(root_name)

    if not root:
        raise RuntimeError(f"Could not find equipment root '{root_name}'.")

    origin = get_marker(root, ROLE_ORIGIN)
    direction = get_marker(root, ROLE_DIRECTION)
    arc_start = get_marker(root, ROLE_ARC_START)
    arc_end = get_marker(root, ROLE_ARC_END)
    arc_outer = get_marker(root, ROLE_ARC_OUTER)
    arc_inner = get_marker(root, ROLE_ARC_INNER)

    if not origin:
        origin = create_marker(
            root, ORIGIN_NAME, ROLE_ORIGIN, Vector((0.0, 0.0, 0.0))
        )

    if not direction:
        direction = create_marker(
            root, DIRECTION_NAME, ROLE_DIRECTION, Vector((0.0, 0.5, 0.0))
        )

    if not arc_start:
        arc_start = create_marker(
            root, ARC_START_NAME, ROLE_ARC_START, Vector((-0.5, 0.0, 0.0))
        )
    if not arc_end:
        arc_end = create_marker(
            root, ARC_END_NAME, ROLE_ARC_END, Vector((0.5, 0.0, 0.0))
        )
    if not arc_outer:
        arc_outer = create_marker(
            root, ARC_OUTER_NAME, ROLE_ARC_OUTER, Vector((0.0, 0.0, 0.45))
        )
    if not arc_inner:
        arc_inner = create_marker(
            root, ARC_INNER_NAME, ROLE_ARC_INNER, Vector((0.0, 0.0, 0.32))
        )

    bpy.context.view_layer.update()
    bpy.ops.object.select_all(action='DESELECT')
    origin.select_set(True)
    direction.select_set(True)
    arc_start.select_set(True)
    arc_end.select_set(True)
    arc_outer.select_set(True)
    arc_inner.select_set(True)
    bpy.context.view_layer.objects.active = arc_outer
    return origin, direction, arc_start, arc_end, arc_outer, arc_inner


def sample_marker_paths(action, marker_pairs, last_frame):
    if not marker_pairs:
        return []

    scene = bpy.context.scene
    start = int(round(action.frame_range[0]))
    paths = [{} for pair in marker_pairs]

    for frame in range(start, max(start, int(last_frame)) + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()

        for index, pair in enumerate(marker_pairs):
            samples = []
            for marker in pair[1:]:
                samples.append(
                    marker.matrix_world.translation.copy()
                    if marker
                    else None
                )
            paths[index][frame] = tuple(samples)

    return paths


def get_visible_effect_frame(previous, current, release, duration):
    end = release + max(1, int(duration)) - 1

    if current < release or previous + 1 > end:
        return None

    # Preserve a short flash that began between two sprite samples.
    if previous < release <= current:
        return release

    return min(current, end)


def create_material():
    material = bpy.data.materials.get(MATERIAL_NAME)

    if not material:
        material = bpy.data.materials.new(MATERIAL_NAME)

    material.use_nodes = True

    if hasattr(material, "surface_render_method"):
        material.surface_render_method = 'DITHERED'
    elif hasattr(material, "blend_method"):
        material.blend_method = 'HASHED'

    material.use_backface_culling = False
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    emission = nodes.new("ShaderNodeEmission")
    color = nodes.new("ShaderNodeAttribute")
    strength = nodes.new("ShaderNodeAttribute")
    mix = nodes.new("ShaderNodeMixShader")
    color.attribute_name = COLOR_ATTRIBUTE
    strength.attribute_name = STRENGTH_ATTRIBUTE
    links.new(color.outputs["Color"], emission.inputs["Color"])
    links.new(strength.outputs["Fac"], emission.inputs["Strength"])
    links.new(color.outputs["Alpha"], mix.inputs[0])
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(emission.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs["Surface"])
    return material


def create_fireball_material():
    material = bpy.data.materials.get(FIREBALL_MATERIAL_NAME)

    if not material:
        material = bpy.data.materials.new(FIREBALL_MATERIAL_NAME)

    material.use_fake_user = True

    if hasattr(material, "asset_mark") and not material.asset_data:
        material.asset_mark()

    material.use_nodes = True

    if hasattr(material, "surface_render_method"):
        material.surface_render_method = 'DITHERED'
    elif hasattr(material, "blend_method"):
        material.blend_method = 'HASHED'

    material.use_backface_culling = False
    nodes = material.node_tree.nodes
    links = material.node_tree.links
    nodes.clear()
    output = nodes.new("ShaderNodeOutputMaterial")
    transparent = nodes.new("ShaderNodeBsdfTransparent")
    emission = nodes.new("ShaderNodeEmission")
    color = nodes.new("ShaderNodeAttribute")
    color_value = nodes.new("ShaderNodeRGBToBW")
    color_ramp = nodes.new("ShaderNodeValToRGB")
    strength = nodes.new("ShaderNodeAttribute")
    coordinates = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise_map = nodes.new("ShaderNodeMapRange")
    facing = nodes.new("ShaderNodeLayerWeight")
    facing_map = nodes.new("ShaderNodeMapRange")
    emission_strength = nodes.new("ShaderNodeMath")
    shaded_strength = nodes.new("ShaderNodeMath")
    strength_scale = nodes.new("ShaderNodeMath")
    alpha_noise = nodes.new("ShaderNodeMath")
    mix = nodes.new("ShaderNodeMixShader")

    coordinates.name = "Fireball Coordinates"
    coordinates.label = "Fireball Coordinates"
    noise.name = "Fireball Noise"
    noise.label = "Fireball Surface Noise"
    noise_map.name = "Fireball Noise Range"
    noise_map.label = "Noise Brightness Range"
    emission_strength.label = "Noise x Brightness"
    facing.label = "Fireball Edge Shading"
    facing_map.label = "Dark Rim / Hot Center"
    shaded_strength.label = "Add Sphere Shading"
    strength_scale.label = "Preserve Fire Color"
    alpha_noise.label = "Noise x Alpha"
    color_value.label = "Palette Position"
    color_ramp.name = "Energy Color Ramp"
    color_ramp.label = "EDIT THESE ENERGY COLORS"

    coordinates.location = (-900, 120)
    noise.location = (-680, 120)
    noise_map.location = (-430, 120)
    strength.location = (-430, -170)
    color.location = (-430, -250)
    color_value.location = (-180, -280)
    color_ramp.location = (40, -330)
    emission_strength.location = (-150, 90)
    facing.location = (-430, -420)
    facing_map.location = (-150, -520)
    shaded_strength.location = (80, 20)
    strength_scale.location = (280, 20)
    alpha_noise.location = (70, -170)
    emission.location = (500, 40)
    transparent.location = (500, 270)
    mix.location = (740, 130)
    output.location = (970, 130)

    color.label = "Per-animation Release Color"
    color.attribute_name = COLOR_ATTRIBUTE
    strength.label = "Per-vertex Release Brightness"
    strength.attribute_name = STRENGTH_ATTRIBUTE
    noise.noise_dimensions = '4D'
    noise.inputs["Scale"].default_value = 5.0
    noise.inputs["Detail"].default_value = 3.0
    noise.inputs["Roughness"].default_value = 0.68
    noise.inputs["W"].default_value = 0.35
    noise_map.inputs["From Min"].default_value = 0.0
    noise_map.inputs["From Max"].default_value = 1.0
    noise_map.inputs["To Min"].default_value = 0.55
    noise_map.inputs["To Max"].default_value = 1.65
    emission_strength.operation = 'MULTIPLY'
    facing_map.inputs["From Min"].default_value = 0.0
    facing_map.inputs["From Max"].default_value = 1.0
    facing_map.inputs["To Min"].default_value = 0.22
    facing_map.inputs["To Max"].default_value = 1.0
    shaded_strength.operation = 'MULTIPLY'
    strength_scale.operation = 'MULTIPLY'
    strength_scale.inputs[1].default_value = 0.28
    alpha_noise.operation = 'MULTIPLY'
    ramp = color_ramp.color_ramp
    ramp.interpolation = 'EASE'
    ramp.elements[0].position = 0.02
    ramp.elements[0].color = (0.055, 0.001, 0.0, 1.0)
    dark_red = ramp.elements.new(0.28)
    dark_red.color = (0.52, 0.004, 0.0, 1.0)
    orange = ramp.elements.new(0.58)
    orange.color = (1.0, 0.075, 0.002, 1.0)
    ramp.elements[-1].position = 0.90
    ramp.elements[-1].color = (1.0, 0.72, 0.025, 1.0)

    links.new(coordinates.outputs["Generated"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], noise_map.inputs["Value"])
    links.new(strength.outputs["Fac"], emission_strength.inputs[0])
    links.new(noise_map.outputs["Result"], emission_strength.inputs[1])
    links.new(facing.outputs["Facing"], facing_map.inputs["Value"])
    links.new(emission_strength.outputs[0], shaded_strength.inputs[0])
    links.new(facing_map.outputs["Result"], shaded_strength.inputs[1])
    links.new(shaded_strength.outputs[0], strength_scale.inputs[0])
    links.new(color.outputs["Color"], color_value.inputs["Color"])
    links.new(color_value.outputs["Val"], color_ramp.inputs["Fac"])
    links.new(color_ramp.outputs["Color"], emission.inputs["Color"])
    links.new(strength_scale.outputs[0], emission.inputs["Strength"])
    links.new(color.outputs["Alpha"], alpha_noise.inputs[0])
    links.new(noise_map.outputs["Result"], alpha_noise.inputs[1])
    links.new(alpha_noise.outputs[0], mix.inputs[0])
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(emission.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs["Surface"])

    return material


def get_basis(direction):
    forward = direction.normalized()
    helper = Vector((0.0, 0.0, 1.0))

    if abs(forward.dot(helper)) > 0.92:
        helper = Vector((0.0, 1.0, 0.0))

    right = forward.cross(helper).normalized()
    up = right.cross(forward).normalized()
    return forward, right, up


def quadratic_bezier(start, control, end, t):
    inverse = 1.0 - t
    return (
        start * (inverse * inverse)
        + control * (2.0 * inverse * t)
        + end * (t * t)
    )


def get_effect_unit_scale():
    try:
        target = rig.get_target()
    except Exception:
        return 1.0

    if rig.get_rig_type(target) != rig.RIG_MESHY:
        return 1.0

    points = [
        target.matrix_world @ point
        for bone in target.data.bones
        for point in (bone.head_local, bone.tail_local)
    ]

    if not points:
        return 1.0

    height = max(point.z for point in points) - min(
        point.z for point in points
    )

    if height <= 0.000001:
        return 1.0

    # Meshy exports may encode the same human-sized skeleton in metres,
    # decimetres or centimetres without placing that conversion on the
    # armature object's scale.  Effect settings use metre-sized values.
    # Choose the power-of-ten conversion that brings the skeleton nearest
    # to a normal human rest height while preserving intentionally different
    # character proportions.
    exponent = round(math.log10(height / 1.8))
    return max(0.01, min(100.0, 10.0 ** exponent))


def build_arc(
    start, end, outer_apex, inner_apex, color, brightness, phase,
    thickness
):
    surface_vertices, surface_colors, surface_strengths = [], [], []
    faces = []
    segments = 32
    bands = (0.0, 0.16, 0.5, 0.84, 1.0)
    fade = max(0.0, 1.0 - phase)
    midpoint = (start + end) * 0.5
    outer_control = outer_apex * 2.0 - midpoint
    inner_control = inner_apex * 2.0 - midpoint

    for segment in range(segments + 1):
        t = float(segment) / float(segments)
        outer = quadratic_bezier(start, outer_control, end, t)
        inner = quadratic_bezier(start, inner_control, end, t)

        for band_index, band in enumerate(bands):
            surface_vertices.append(outer.lerp(inner, band))

            if band_index in (0, len(bands) - 1):
                surface_colors.append((*color[:3], 0.0))
                surface_strengths.append(1.0)
            elif band_index == 2:
                surface_colors.append((1.0, 0.98, 0.92, color[3] * fade))
                surface_strengths.append(brightness)
            else:
                surface_colors.append((*color[:3], color[3] * fade * 0.82))
                surface_strengths.append(brightness * 0.48)

    band_count = len(bands)

    if thickness <= 0.000001:
        vertices = [tuple(vertex) for vertex in surface_vertices]

        for segment in range(segments):
            base = segment * band_count
            next_base = (segment + 1) * band_count
            for band in range(band_count - 1):
                faces.append((
                    base + band,
                    next_base + band,
                    next_base + band + 1,
                    base + band + 1,
                ))

        return vertices, faces, surface_colors, surface_strengths

    chord = end - start
    width = outer_apex - inner_apex
    normal = chord.cross(width)

    if normal.length < 0.000001:
        normal = chord.cross(outer_apex - midpoint)

    if normal.length < 0.000001:
        normal = Vector((0.0, 0.0, 1.0))
    else:
        normal.normalize()

    offset = normal * (thickness * 0.5)
    surface_count = len(surface_vertices)
    vertices = [
        tuple(vertex + offset)
        for vertex in surface_vertices
    ] + [
        tuple(vertex - offset)
        for vertex in surface_vertices
    ]
    colors = list(surface_colors) + list(surface_colors)
    strengths = list(surface_strengths) + list(surface_strengths)

    for segment in range(segments):
        base = segment * band_count
        next_base = (segment + 1) * band_count
        for band in range(band_count - 1):
            faces.append((
                base + band,
                next_base + band,
                next_base + band + 1,
                base + band + 1,
            ))
            faces.append((
                surface_count + base + band + 1,
                surface_count + next_base + band + 1,
                surface_count + next_base + band,
                surface_count + base + band,
            ))

    side_color = (*color[:3], color[3] * fade * 0.55)
    side_strength = brightness * 0.45

    for boundary in (0, band_count - 1):
        for segment in range(segments):
            first = surface_vertices[segment * band_count + boundary]
            second = surface_vertices[(segment + 1) * band_count + boundary]
            base = len(vertices)
            vertices.extend((
                tuple(first + offset),
                tuple(second + offset),
                tuple(second - offset),
                tuple(first - offset),
            ))
            colors.extend((side_color,) * 4)
            strengths.extend((side_strength,) * 4)
            faces.append((base, base + 1, base + 2, base + 3))

    return vertices, faces, colors, strengths


def build_disk(origin, direction, size, color, brightness, phase):
    vertices, faces, colors, strengths = [], [], [], []
    forward, right, up = get_basis(direction)
    segments = 16
    fade = max(0.2, 1.0 - phase * 0.75)
    radii = (0.0, size * 0.32, size * 0.78, size)

    for ring, radius in enumerate(radii):
        count = 1 if ring == 0 else segments

        for index in range(count):
            angle = 2.0 * math.pi * float(index) / float(segments)
            vertices.append(tuple(origin + (
                right * math.cos(angle) + up * math.sin(angle)
            ) * radius))

            if ring == 0:
                rgba, strength = (1.0, 0.98, 0.92, fade), brightness
            elif ring == 1:
                rgba = (1.0, 0.96, 0.86, color[3] * fade)
                strength = brightness * 0.72
            elif ring == 2:
                breakup = 0.82 + 0.18 * math.sin(index * 4.73)
                rgba = (*color[:3], color[3] * fade * breakup)
                strength = brightness * 0.42
            else:
                rgba, strength = (*color[:3], 0.0), 1.0

            colors.append(rgba)
            strengths.append(strength)

    rings = (1, 1 + segments, 1 + segments * 2)

    for index in range(segments):
        next_index = (index + 1) % segments
        faces.append((0, rings[0] + index, rings[0] + next_index))

        for ring in range(2):
            a, b = rings[ring], rings[ring + 1]
            faces.append((
                a + index, b + index, b + next_index, a + next_index
            ))

    # Give the Disk a shallow luminous volume. The front and back retain the
    # soft radial gradient while a colored wall at the main glow radius stays
    # visible when the disk is viewed almost edge-on in E/W directions.
    depth = size * max(0.0, defaults.RELEASE_DISK_DEPTH_RATIO)
    half_depth = forward * depth * 0.5
    base_vertices = [Vector(vertex) for vertex in vertices]
    base_faces = list(faces)
    base_count = len(base_vertices)
    vertices = [tuple(vertex - half_depth) for vertex in base_vertices]
    vertices.extend(tuple(vertex + half_depth) for vertex in base_vertices)
    colors = colors + list(colors)
    strengths = strengths + list(strengths)
    faces = list(base_faces)

    for face in base_faces:
        faces.append(tuple(base_count + index for index in reversed(face)))

    rim_start = rings[1]

    for index in range(segments):
        next_index = (index + 1) % segments
        faces.append((
            rim_start + index,
            rim_start + next_index,
            base_count + rim_start + next_index,
            base_count + rim_start + index,
        ))

    return vertices, faces, colors, strengths


def tangent_safe_power(value, exponent, window=0.18):
    if value <= 0.0:
        return 0.0

    if value >= window:
        return value ** exponent

    x = value / window
    end_value = window ** exponent
    end_slope = exponent * (window ** (exponent - 1.0))
    x2 = x * x
    x3 = x2 * x

    return (
        (-2.0 * x3 + 3.0 * x2) * end_value
        + (x3 - x2) * end_slope * window
    )


def build_cone(
    origin,
    direction,
    length,
    radius,
    radius_2,
    curve,
    base_roundness,
    color,
    brightness,
    phase,
    reversed_cone=False,
    palette=None
):
    vertices, faces, colors, strengths = [], [], [], []
    forward, right, up = get_basis(direction)
    segments = 16
    fade = max(0.2, 1.0 - phase * 0.7)
    ring_count = 24
    curve = max(0.1, min(3.0, float(curve)))
    shoulder_smoothness = max(0.0, min(1.0, float(base_roundness)))
    rings = []

    for ring in range(ring_count):
        t = float(ring) / float(ring_count - 1)
        profile_t = t if reversed_cone else 1.0 - t

        if shoulder_smoothness > 0.000001:
            smoothing_window = 0.04 + 0.42 * shoulder_smoothness
            curved_t = tangent_safe_power(
                profile_t,
                curve,
                window=smoothing_window
            )
        else:
            curved_t = profile_t ** curve

        ring_radius = radius + (radius_2 - radius) * curved_t

        if curve > 1.0 and profile_t > 0.0:
            bulge = (
                radius
                * 0.35
                * min(1.5, curve - 1.0)
                * (math.sin(math.pi * profile_t) ** 2.0)
            )
            ring_radius += bulge

        rings.append((t * length, max(0.001, ring_radius)))

    for ring, (distance, radius) in enumerate(rings):
        for index in range(segments):
            angle = 2.0 * math.pi * float(index) / float(segments)
            vertices.append(tuple(
                origin + forward * distance
                + (right * math.cos(angle) + up * math.sin(angle)) * radius
            ))

            if palette:
                core_color, body_color, edge_color = palette
                blend = min(1.0, t * 1.35)
                rgba = tuple(
                    body_color[channel] * (1.0 - blend)
                    + edge_color[channel] * blend
                    for channel in range(3)
                ) + (color[3] * fade * (1.0 - 0.22 * t),)
                strength = brightness * (0.92 - 0.42 * t)
            elif ring == 0:
                rgba, strength = (1.0, 0.98, 0.92, fade), brightness
            elif ring == 1:
                rgba = (1.0, 0.95, 0.82, color[3] * fade)
                strength = brightness * 0.72
            elif ring < len(rings) - 1:
                breakup = 0.78 + 0.22 * math.sin(index * 5.37)
                rgba = (*color[:3], color[3] * fade * breakup)
                strength = brightness * 0.4
            else:
                rgba, strength = (*color[:3], 0.0), 1.0

            colors.append(rgba)
            strengths.append(strength)

    for ring in range(len(rings) - 1):
        a, b = ring * segments, (ring + 1) * segments

        for index in range(segments):
            next_index = (index + 1) % segments
            faces.append((
                a + index, b + index, b + next_index, a + next_index
            ))

    return vertices, faces, colors, strengths


def energy_palette(color, style='AUTO'):
    """Derive a hot core, body and dark edge from one user color."""
    presets = {
        'FIRE': (
            (1.0, 0.92, 0.16),
            (1.0, 0.25, 0.015),
            (0.38, 0.008, 0.001),
        ),
        'ICE': (
            (0.82, 1.0, 1.0),
            (0.04, 0.58, 1.0),
            (0.005, 0.08, 0.42),
        ),
        'LIGHTNING': (
            (0.96, 1.0, 1.0),
            (0.18, 0.52, 1.0),
            (0.08, 0.02, 0.52),
        ),
        'ARCANE': (
            (1.0, 0.62, 1.0),
            (0.62, 0.06, 1.0),
            (0.20, 0.005, 0.38),
        ),
    }

    if style in presets:
        return presets[style]

    hue, saturation, value = colorsys.rgb_to_hsv(*color[:3])
    warm = hue < 0.20 or hue > 0.92
    core_hue = (hue + (0.055 if warm else -0.035)) % 1.0
    edge_hue = (hue + (-0.045 if warm else 0.035)) % 1.0
    core = colorsys.hsv_to_rgb(core_hue, min(0.82, saturation * 0.72), 1.0)
    body = colorsys.hsv_to_rgb(hue, max(0.72, saturation), max(0.72, value))
    edge = colorsys.hsv_to_rgb(edge_hue, 1.0, max(0.28, value * 0.58))
    return core, body, edge


def build_energy_ribbons(
    origin, direction, length, radius, radius_2, color, brightness, phase,
    palette_style='AUTO'
):
    """Build reusable flame/energy tongues curling around a beam surface."""
    forward, right, up = get_basis(direction)
    vertices, faces, colors, strengths = [], [], [], []
    core, body, edge = energy_palette(color, palette_style)
    tongue_count, steps = 7, 11
    fade = max(0.18, 1.0 - phase * 0.78)

    for tongue in range(tongue_count):
        base_angle = 2.0 * math.pi * tongue / tongue_count + tongue * 0.31
        tongue_length = length * (0.38 + 0.48 * (0.5 + 0.5 * math.sin(tongue * 4.73)))
        start_t = 0.03 + 0.12 * (0.5 + 0.5 * math.sin(tongue * 2.91))
        base = len(vertices)

        for step in range(steps):
            u = float(step) / float(steps - 1)
            t = min(1.0, start_t + u * tongue_length / max(length, 0.001))
            beam_radius = radius + (radius_2 - radius) * t
            wave = math.sin(u * math.pi * (2.0 + tongue % 3) + tongue * 1.17)
            angle = base_angle + u * (0.65 + 0.22 * tongue) + wave * 0.16
            radial = right * math.cos(angle) + up * math.sin(angle)
            tangent = -right * math.sin(angle) + up * math.cos(angle)
            lift = beam_radius * (1.04 + 0.20 * math.sin(math.pi * u))
            center = origin + forward * (t * length) + radial * lift
            half_width = max(radius * 0.018, radius * 0.105 * math.sin(math.pi * u))
            vertices.extend((
                tuple(center - tangent * half_width),
                tuple(center + tangent * half_width),
            ))
            tip_fade = (1.0 - u ** 3.0) * fade
            ribbon_color = core if tongue % 3 == 0 else body if tongue % 3 == 1 else edge
            colors.extend((
                (*ribbon_color, color[3] * tip_fade),
                (*ribbon_color, color[3] * tip_fade),
            ))
            strengths.extend((brightness * (0.65 + 0.25 * (tongue % 3 == 0)),) * 2)

        for step in range(steps - 1):
            a = base + step * 2
            faces.append((a, a + 1, a + 3, a + 2))

    return vertices, faces, colors, strengths


def combine_geometry(parts):
    vertices, faces, colors, strengths = [], [], [], []

    for part in parts:
        part_vertices, part_faces, part_colors, part_strengths = part
        offset = len(vertices)
        vertices.extend(part_vertices)
        colors.extend(part_colors)
        strengths.extend(part_strengths)
        faces.extend(
            tuple(offset + index for index in face)
            for face in part_faces
        )

    return vertices, faces, colors, strengths


def get_camera_plane_basis(direction):
    """Return a beam axis and width axis lying in the render-camera plane."""
    camera = bpy.context.scene.camera

    if camera:
        normal = (
            camera.matrix_world.to_quaternion()
            @ Vector((0.0, 0.0, 1.0))
        ).normalized()
    else:
        normal = Vector((0.0, 0.0, 1.0))

    projected = direction - normal * direction.dot(normal)

    if projected.length < 0.000001:
        if camera:
            projected = (
                camera.matrix_world.to_quaternion()
                @ Vector((1.0, 0.0, 0.0))
            )
        else:
            projected = Vector((1.0, 0.0, 0.0))

    forward = projected.normalized()
    width = normal.cross(forward).normalized()
    return forward, width, normal


def build_2d_energy_cue(
    origin, direction, size, length, radius, radius_2, curve,
    shoulder_smoothness, color, brightness, phase,
    palette_style='AUTO'
):
    """Build a layered camera-facing launch cue intended for sprite output."""
    forward, width, normal = get_camera_plane_basis(direction)
    core, body, edge = energy_palette(color, palette_style)
    fade = max(0.0, 1.0 - phase)
    parts = []
    steps = 30

    def profile(t):
        if shoulder_smoothness > 0.000001:
            window = 0.04 + 0.42 * min(1.0, shoulder_smoothness)
            shaped = tangent_safe_power(t, max(0.1, curve), window)
        else:
            shaped = t ** max(0.1, curve)
        return radius + (radius_2 - radius) * shaped

    def beam_layer(scale, rgb, alpha, strength, normal_offset, noise):
        vertices, faces, colors, strengths = [], [], [], []

        for step in range(steps):
            t = float(step) / float(steps - 1)
            distance = t * length
            base_width = max(0.001, profile(t) * scale)
            animated = phase * math.pi * 2.0
            upper_noise = noise * base_width * (
                math.sin(t * 21.0 + animated + scale * 4.1)
                + 0.42 * math.sin(t * 47.0 - animated * 0.7)
            )
            lower_noise = noise * base_width * (
                math.sin(t * 25.0 - animated + scale * 7.3)
                + 0.38 * math.sin(t * 39.0 + animated * 0.5)
            )
            center = origin + forward * distance + normal * normal_offset
            vertices.extend((
                tuple(center + width * (base_width + upper_noise)),
                tuple(center - width * (base_width + lower_noise)),
            ))
            tip_alpha = alpha * fade * (1.0 - 0.18 * t)
            colors.extend(((*rgb, tip_alpha), (*rgb, tip_alpha)))
            strengths.extend((strength, strength))

        for step in range(steps - 1):
            a = step * 2
            faces.append((a, a + 1, a + 3, a + 2))

        return vertices, faces, colors, strengths

    # Back-to-front layers: silhouette/glow, colored body and hot core.
    parts.append(beam_layer(
        1.18, edge, color[3] * 0.48, brightness * 0.34, 0.0, 0.12
    ))
    parts.append(beam_layer(
        0.76, body, color[3] * 0.82, brightness * 0.64, 0.0015, 0.08
    ))
    parts.append(beam_layer(
        0.30, core, color[3] * 0.96, brightness, 0.003, 0.035
    ))

    # Layered launch orb, also flat in the camera plane.
    orb_vertices, orb_faces, orb_colors, orb_strengths = [], [], [], []
    orb_segments = 32

    for layer, (scale, rgb, alpha, strength) in enumerate((
        (1.18, edge, 0.50, brightness * 0.38),
        (0.83, body, 0.86, brightness * 0.68),
        (0.43, core, 0.98, brightness),
    )):
        center_index = len(orb_vertices)
        layer_center = origin + normal * (0.0015 * layer)
        orb_vertices.append(tuple(layer_center))
        orb_colors.append((*rgb, color[3] * alpha * fade))
        orb_strengths.append(strength)

        for index in range(orb_segments):
            angle = math.pi * 2.0 * index / orb_segments
            wobble = 1.0 + 0.075 * math.sin(index * 4.73 + phase * 6.0)
            point = (
                layer_center
                + forward * math.cos(angle) * size * scale * wobble
                + width * math.sin(angle) * size * scale * wobble
            )
            orb_vertices.append(tuple(point))
            orb_colors.append((*rgb, color[3] * alpha * fade))
            orb_strengths.append(strength)

        rim = center_index + 1
        for index in range(orb_segments):
            orb_faces.append((
                center_index,
                rim + index,
                rim + (index + 1) % orb_segments,
            ))

    parts.append((orb_vertices, orb_faces, orb_colors, orb_strengths))

    # Long tapered tongues outside the body silhouette.
    tongue_vertices, tongue_faces = [], []
    tongue_colors, tongue_strengths = [], []
    tongue_steps = 12

    for tongue in range(8):
        side = 1.0 if tongue % 2 == 0 else -1.0
        start_t = 0.04 + 0.055 * (tongue // 2)
        reach = 0.35 + 0.075 * (tongue % 4)
        base = len(tongue_vertices)

        for step in range(tongue_steps):
            u = float(step) / float(tongue_steps - 1)
            t = min(0.96, start_t + reach * u)
            wave = math.sin(u * math.pi * (2.0 + tongue % 3) + tongue)
            outside = profile(t) * (1.04 + 0.42 * math.sin(math.pi * u))
            center = (
                origin + forward * (t * length)
                + width * side * (outside + wave * radius * 0.08)
                + normal * 0.0045
            )
            half = max(0.0008, radius * 0.045 * math.sin(math.pi * u))
            tongue_vertices.extend((
                tuple(center - width * half),
                tuple(center + width * half),
            ))
            tongue_rgb = core if tongue % 3 == 0 else body
            tongue_alpha = color[3] * fade * (1.0 - u ** 2.5)
            tongue_colors.extend((
                (*tongue_rgb, tongue_alpha),
                (*tongue_rgb, tongue_alpha),
            ))
            tongue_strengths.extend((brightness * 0.82,) * 2)

        for step in range(tongue_steps - 1):
            a = base + step * 2
            tongue_faces.append((a, a + 1, a + 3, a + 2))

    parts.append((
        tongue_vertices, tongue_faces, tongue_colors, tongue_strengths
    ))
    return combine_geometry(parts)


def build_fireball_cue(
    origin,
    direction,
    size,
    length,
    radius,
    radius_2,
    curve,
    shoulder_smoothness,
    color,
    brightness,
    phase,
    palette_style='AUTO'
):
    forward, right, up = get_basis(direction)
    fade = max(0.18, 1.0 - phase * 0.78)
    parts = []
    core_color, body_color, edge_color = energy_palette(color, palette_style)

    # Hot origin sphere.
    sphere_vertices, sphere_faces = [], []
    sphere_colors, sphere_strengths = [], []
    rings, segments = 7, 16
    sphere_radius = size * (1.0 + phase * 0.18)

    for ring in range(rings):
        latitude = -0.5 * math.pi + math.pi * float(ring) / float(rings - 1)
        ring_radius = math.cos(latitude) * sphere_radius
        axial = math.sin(latitude) * sphere_radius

        for index in range(segments):
            angle = 2.0 * math.pi * float(index) / float(segments)
            position = (
                origin
                + forward * axial
                + right * math.cos(angle) * ring_radius
                + up * math.sin(angle) * ring_radius
            )
            sphere_vertices.append(tuple(position))
            heat = max(0.0, math.cos(latitude))
            sphere_color = tuple(
                body_color[channel] * (1.0 - heat)
                + core_color[channel] * heat
                for channel in range(3)
            )
            sphere_colors.append((*sphere_color, color[3] * fade))
            sphere_strengths.append(brightness * (0.62 + 0.30 * heat))

    for ring in range(rings - 1):
        a, b = ring * segments, (ring + 1) * segments

        for index in range(segments):
            next_index = (index + 1) % segments
            sphere_faces.append((
                a + index, b + index, b + next_index, a + next_index
            ))

    parts.append((
        sphere_vertices, sphere_faces, sphere_colors, sphere_strengths
    ))

    # Three translucent nested shells create a readable energy gradient.
    parts.append(build_cone(
        origin,
        direction,
        length,
        radius,
        radius_2,
        curve,
        shoulder_smoothness,
        (*edge_color, color[3] * 0.38),
        brightness * 0.42,
        phase,
        True,
        (edge_color, edge_color, edge_color)
    ))
    parts.append(build_cone(
        origin,
        direction,
        length * 0.97,
        radius * 0.72,
        max(radius_2 * 0.72, 0.001),
        curve,
        shoulder_smoothness,
        (*body_color, color[3] * 0.68),
        brightness * 0.68,
        phase,
        True,
        (body_color, body_color, edge_color)
    ))
    parts.append(build_cone(
        origin,
        direction,
        length * 0.91,
        radius * 0.34,
        max(radius_2 * 0.34, 0.001),
        curve,
        shoulder_smoothness,
        (*core_color, color[3] * 0.92),
        brightness,
        phase,
        True,
        (core_color, core_color, body_color)
    ))
    parts.append(build_energy_ribbons(
        origin, direction, length, radius, radius_2,
        color, brightness, phase, palette_style
    ))

    # Irregular halo torus around the launch point.
    halo_vertices, halo_faces = [], []
    halo_colors, halo_strengths = [], []
    halo_segments, tube_segments = 24, 4
    major_radius = size * (1.38 + phase * 0.35)
    tube_radius = max(size * 0.045, 0.002)

    for index in range(halo_segments):
        angle = 2.0 * math.pi * float(index) / float(halo_segments)
        irregular = 1.0 + 0.10 * math.sin(index * 4.37 + 0.8)
        radial = right * math.cos(angle) + up * math.sin(angle)

        for tube in range(tube_segments):
            tube_angle = 2.0 * math.pi * float(tube) / float(tube_segments)
            position = (
                origin
                + radial * (
                    major_radius * irregular
                    + tube_radius * math.cos(tube_angle)
                )
                + forward * tube_radius * math.sin(tube_angle)
            )
            halo_vertices.append(tuple(position))
            halo_color = core_color if index % 3 == 0 else body_color
            halo_colors.append((*halo_color, color[3] * fade * 0.72))
            halo_strengths.append(brightness * 0.62)

    for index in range(halo_segments):
        next_index = (index + 1) % halo_segments
        a, b = index * tube_segments, next_index * tube_segments

        for tube in range(tube_segments):
            next_tube = (tube + 1) % tube_segments
            halo_faces.append((
                a + tube, b + tube, b + next_tube, a + next_tube
            ))

    parts.append((halo_vertices, halo_faces, halo_colors, halo_strengths))

    # Flat radial spark streaks around the halo.
    spark_vertices, spark_faces = [], []
    spark_colors, spark_strengths = [], []

    for index in range(12):
        angle = 2.0 * math.pi * float(index) / 12.0 + 0.17
        radial = right * math.cos(angle) + up * math.sin(angle)
        tangent = -right * math.sin(angle) + up * math.cos(angle)
        jitter = 0.82 + 0.22 * math.sin(index * 7.13)
        start = origin + radial * major_radius * jitter
        spark_length = size * (0.22 + 0.18 * (0.5 + 0.5 * math.sin(index * 5.91)))
        half_width = max(size * 0.014, 0.001)
        base = len(spark_vertices)
        spark_vertices.extend((
            tuple(start - tangent * half_width),
            tuple(start + tangent * half_width),
            tuple(start + radial * spark_length + tangent * half_width * 0.25),
            tuple(start + radial * spark_length - tangent * half_width * 0.25),
        ))
        spark_faces.append((base, base + 1, base + 2, base + 3))
        spark_rgb = core_color if index % 2 == 0 else body_color
        spark_hot_color = (*spark_rgb, fade)
        spark_colors.extend((
            spark_hot_color,
            spark_hot_color,
            (*color[:3], 0.0),
            (*color[:3], 0.0),
        ))
        spark_strengths.extend((
            brightness, brightness, 1.0, 1.0
        ))

    parts.append((spark_vertices, spark_faces, spark_colors, spark_strengths))
    return combine_geometry(parts)


def create_effect_object(
    origin, direction_point, shape, size, color, brightness, phase,
    collection, reversed_cone=False, cone_length=None, cone_radius=None,
    cone_radius_2=None, cone_curve=1.0, cone_base_roundness=0.0,
    custom_material=None, preview=False, energy_palette_style='AUTO',
    size_start=None, size_end=None, length_start=None, length_end=None,
    peak=0.35,
    arc_points=None,
    arc_thickness=defaults.RELEASE_ARC_THICKNESS,
    emit_light=True,
    name="__JOHAN_RELEASE_EFFECT"
):
    direction = direction_point - origin

    # Disk/cone effects use the legacy Origin and Direction markers.  An Arc
    # is defined entirely by its four dedicated markers, so overlapping legacy
    # markers must not suppress otherwise valid Arc geometry.
    if shape != 'ARC' and direction.length < 0.000001:
        return None

    unit_scale = get_effect_unit_scale()
    raw_size = float(size)
    raw_length = float(
        cone_length if cone_length is not None else raw_size
    )
    maximum_size = max(0.001, raw_size * unit_scale)
    maximum_length = max(0.001, raw_length * unit_scale)

    if shape == 'FIREBALL':
        peak = max(0.0, min(1.0, float(peak)))

        if phase <= peak:
            blend = 1.0 if peak <= 0.000001 else phase / peak
            start_size = (
                maximum_size
                if size_start is None
                else float(size_start) * unit_scale
            )
            start_length = (
                maximum_length
                if length_start is None
                else float(length_start) * unit_scale
            )
            target_size, target_length = maximum_size, maximum_length
        else:
            blend = (
                1.0
                if peak >= 0.999999
                else (phase - peak) / (1.0 - peak)
            )
            start_size, start_length = maximum_size, maximum_length
            target_size = (
                maximum_size
                if size_end is None
                else float(size_end) * unit_scale
            )
            target_length = (
                maximum_length
                if length_end is None
                else float(length_end) * unit_scale
            )

        blend = blend * blend * (3.0 - 2.0 * blend)
        size = start_size + (target_size - start_size) * blend
        cone_length = start_length + (target_length - start_length) * blend
    else:
        size = maximum_size
        cone_length = maximum_length

    size = max(0.001, float(size))
    brightness = max(1.0, float(brightness))
    if shape == 'ARC':
        if not arc_points or len(arc_points) != 4 or any(
            point is None for point in arc_points
        ):
            raise RuntimeError(
                "Arc effect requires Start, End, Outer Apex and Inner Apex markers."
            )
        vertices, faces, colors, strengths = build_arc(
            arc_points[0],
            arc_points[1],
            arc_points[2],
            arc_points[3],
            color,
            brightness,
            phase,
            max(0.0, float(arc_thickness)) * unit_scale
        )
        size = max(
            (arc_points[1] - arc_points[0]).length,
            (arc_points[2] - arc_points[3]).length,
            0.001
        )
    elif shape in ('CONE', 'FIREBALL'):
        cone_length = max(
            0.001,
            float(cone_length)
        )
        cone_radius = max(0.001, (
            size * 0.58
            if cone_radius is None
            else float(cone_radius) * unit_scale
        ))
        cone_radius_2 = max(0.001, (
            cone_radius * 0.28
            if cone_radius_2 is None
            else float(cone_radius_2) * unit_scale
        ))
        if shape == 'FIREBALL':
            vertices, faces, colors, strengths = build_fireball_cue(
                origin,
                direction,
                size,
                cone_length,
                cone_radius,
                cone_radius_2,
                cone_curve,
                cone_base_roundness,
                color,
                brightness,
                phase,
                energy_palette_style
            )
        else:
            vertices, faces, colors, strengths = build_cone(
                origin,
                direction,
                cone_length,
                cone_radius,
                cone_radius_2,
                cone_curve,
                cone_base_roundness,
                color,
                brightness,
                phase,
                reversed_cone
            )
    else:
        vertices, faces, colors, strengths = build_disk(
            origin, direction, size, color, brightness, phase
        )
    mesh = bpy.data.meshes.new(name + "_MESH")
    mesh.from_pydata(vertices, [], faces)
    mesh.update()
    color_attribute = mesh.color_attributes.new(
        name=COLOR_ATTRIBUTE, type='FLOAT_COLOR', domain='POINT'
    )

    for index, value in enumerate(colors):
        color_attribute.data[index].color = value

    strength_attribute = mesh.attributes.new(
        name=STRENGTH_ATTRIBUTE, type='FLOAT', domain='POINT'
    )

    for index, value in enumerate(strengths):
        strength_attribute.data[index].value = value

    obj = bpy.data.objects.new(name, mesh)
    collection.objects.link(obj)
    obj.data.materials.append(
        custom_material
        if custom_material
        else create_material()
    )
    obj.hide_render = preview
    obj.show_in_front = preview

    if defaults.RELEASE_LIGHT_ENABLED and emit_light:
        if shape == 'FIREBALL':
            light_color = energy_palette(
                color, energy_palette_style
            )[1]
        else:
            light_color = color[:3]

        light_data = bpy.data.lights.new(name + "_LIGHT_DATA", 'POINT')
        fade = max(0.0, 1.0 - phase)
        light_data.color = light_color
        light_data.energy = (
            defaults.RELEASE_LIGHT_POWER
            * (brightness / max(1.0, defaults.RELEASE_EFFECT_BRIGHTNESS))
            * fade * fade
        )
        light_data.shadow_soft_size = max(
            0.01, size * defaults.RELEASE_LIGHT_RADIUS_RATIO
        )
        # Sprite sheets contain a separate copied light for every visible
        # frame and direction.  A finite range prevents every light from
        # being evaluated against the entire sheet, and shadows are not
        # useful enough at 96 px to justify their render cost.
        light_data.use_shadow = False
        if hasattr(light_data, "use_custom_distance"):
            light_data.use_custom_distance = True
        light_data.cutoff_distance = max(
            defaults.RELEASE_LIGHT_MIN_CUTOFF,
            size * defaults.RELEASE_LIGHT_CUTOFF_MULTIPLIER
        )
        light_obj = bpy.data.objects.new(name + "_LIGHT", light_data)
        collection.objects.link(light_obj)
        if shape == 'ARC' and arc_points:
            light_obj.location = sum(
                arc_points,
                Vector((0.0, 0.0, 0.0))
            ) / 4.0
        else:
            light_obj.location = origin.lerp(
                direction_point, defaults.RELEASE_LIGHT_POSITION
            )
        light_obj.hide_render = preview
        light_obj.parent = obj
        light_obj.matrix_parent_inverse = obj.matrix_world.inverted()

    return obj


def create_effects_from_paths(
    paths, effect_frame, release_frame, duration, shape, size,
    color, brightness, reversed_cone, cone_length, cone_radius,
    cone_radius_2, cone_curve, cone_base_roundness,
    custom_material, collection, energy_palette_style='AUTO',
    size_start=None, size_end=None, length_start=None, length_end=None,
    peak=0.35,
    emit_light=True,
    arc_thickness=defaults.RELEASE_ARC_THICKNESS
):
    result = []
    phase = max(0.0, min(1.0,
        float(effect_frame - release_frame) / float(max(1, duration - 1))
    ))

    for index, path in enumerate(paths):
        sample = path.get(effect_frame)

        if not sample:
            continue

        obj = create_effect_object(
            sample[0], sample[1], shape, size, color, brightness, phase,
            collection,
            reversed_cone=reversed_cone,
            cone_length=cone_length,
            cone_radius=cone_radius,
            cone_radius_2=cone_radius_2,
            cone_curve=cone_curve,
            cone_base_roundness=cone_base_roundness,
            custom_material=custom_material,
            energy_palette_style=energy_palette_style,
            size_start=size_start,
            size_end=size_end,
            length_start=length_start,
            length_end=length_end,
            peak=peak,
            arc_points=sample[2:6],
            arc_thickness=arc_thickness,
            emit_light=emit_light,
            name=f"__JOHAN_RELEASE_EFFECT_{index}"
        )

        if obj:
            result.append(obj)

    return result


def delete_collection(collection):
    if not collection:
        return

    for obj in list(collection.objects):
        data = obj.data
        object_type = obj.type
        bpy.data.objects.remove(obj, do_unlink=True)

        if data and data.users == 0 and object_type == 'MESH':
            bpy.data.meshes.remove(data)

        elif data and data.users == 0 and object_type == 'LIGHT':
            bpy.data.lights.remove(data)

    if collection.name in bpy.data.collections:
        bpy.data.collections.remove(collection)


def clear_preview():
    delete_collection(bpy.data.collections.get(PREVIEW_COLLECTION_NAME))


def update_preview(scene):
    _preview_frames[scene.as_pointer()] = int(scene.frame_current)
    clear_preview()

    if not getattr(scene, "johan_release_preview", False):
        return

    if bpy.data.collections.get("__JOHAN_SPRITE_SNAPSHOTS"):
        return

    target = rig.get_target()

    if not target or not target.animation_data or not target.animation_data.action:
        return

    mapping = animation_sets.get_mapping(scene, target.animation_data.action.name)

    jobs = get_release_jobs(mapping)
    right_trail_enabled = bool(mapping and mapping.trail_enabled)
    left_trail_enabled = bool(mapping and mapping.left_trail_enabled)
    trail_enabled = right_trail_enabled or left_trail_enabled

    if not jobs and not trail_enabled:
        return

    frame = int(scene.frame_current)
    action = target.animation_data.action
    action_start = int(round(action.frame_range[0]))
    action_end = int(round(action.frame_range[1]))
    trail_start = max(action_start, int(mapping.trail_start_frame))
    trail_stop = (
        action_end + 1
        if int(mapping.trail_duration) == 0
        else trail_start + int(mapping.trail_duration)
    )
    trail_visible = (
        trail_enabled
        and trail_start <= frame < trail_stop + int(mapping.trail_fade_length)
    )
    active_jobs = [
        job
        for job in jobs
        if (
            job["settings"]["frame"]
            <= frame
            < job["settings"]["frame"]
            + max(1, job["settings"]["duration"])
        )
    ]

    if not active_jobs and not trail_visible:
        return

    collection = bpy.data.collections.new(PREVIEW_COLLECTION_NAME)
    scene.collection.children.link(collection)
    for index, job in enumerate(active_jobs):
        pair = job["pair"]
        settings = job["settings"]
        root, origin, direction, arc_start, arc_end, arc_outer, arc_inner = pair
        phase = (
            float(frame - settings["frame"])
            / float(max(1, settings["duration"] - 1))
        )
        create_effect_object(
            origin.matrix_world.translation.copy(),
            direction.matrix_world.translation.copy(),
            settings["shape"],
            settings["size"],
            settings["color"],
            settings["brightness"],
            phase,
            collection,
            reversed_cone=settings["reversed_cone"],
            cone_length=settings["cone_length"],
            cone_radius=settings["cone_radius"],
            cone_radius_2=settings["cone_radius_2"],
            cone_curve=settings["cone_curve"],
            cone_base_roundness=settings["cone_base_roundness"],
            custom_material=settings["custom_material"],
            energy_palette_style=settings["energy_palette"],
            size_start=settings["size_start"],
            size_end=settings["size_end"],
            length_start=settings["length_start"],
            length_end=settings["length_end"],
            peak=settings["peak"],
            arc_points=(
                arc_start.matrix_world.translation.copy() if arc_start else None,
                arc_end.matrix_world.translation.copy() if arc_end else None,
                arc_outer.matrix_world.translation.copy() if arc_outer else None,
                arc_inner.matrix_world.translation.copy() if arc_inner else None,
            ),
            arc_thickness=settings["arc_thickness"],
            emit_light=settings["emit_light"],
            preview=True,
            name=f"__JOHAN_RELEASE_PREVIEW_{job['hand']}_{index}"
        )

    if trail_visible:
        marker_pairs = trails.get_trail_pairs(right_trail_enabled, left_trail_enabled)

        if marker_pairs:
            fade_frames = max(1, int(mapping.trail_fade_length))
            trail_paths = trails.sample_trail_paths(
                action,
                marker_pairs,
                min(frame, trail_stop - 1),
                first_frame=frame - fade_frames
            )
            custom_material = (
                mapping.trail_custom_material
                if mapping.trail_shader_mode == 'CUSTOM'
                else None
            )
            trails.create_trails_from_paths(
                action,
                frame,
                fade_frames,
                tuple(mapping.trail_color),
                mapping.trail_core_brightness,
                mapping.trail_edge_softness,
                mapping.trail_noise,
                collection,
                trail_paths,
                custom_material,
                mapping.trail_emit_light
            )


def redraw_viewports():
    window_manager = getattr(bpy.context, "window_manager", None)

    if not window_manager:
        return

    for window in window_manager.windows:
        for area in window.screen.areas:
            if area.type == 'VIEW_3D':
                area.tag_redraw()


def refresh_preview_for_frame(scene):
    global _preview_update_running

    if _preview_update_running:
        return

    _preview_update_running = True

    try:
        update_preview(scene)
        redraw_viewports()
    except Exception as error:
        print("Johan release preview:", str(error))
    finally:
        _preview_update_running = False


def show_release_preview_at_effect_frame(context, settings_prefix=""):
    scene = context.scene
    target = rig.get_target()

    if not target.animation_data or not target.animation_data.action:
        refresh_preview_for_frame(scene)
        return

    mapping = animation_sets.get_mapping(
        scene, target.animation_data.action.name
    )

    if not mapping:
        refresh_preview_for_frame(scene)
        return

    frame = int(getattr(
        mapping, settings_prefix + "release_effect_frame"
    ))
    scene.frame_set(frame)
    context.view_layer.update()
    refresh_preview_for_frame(scene)


@persistent
def on_frame_change(scene, depsgraph=None):
    refresh_preview_for_frame(scene)


@persistent
def on_depsgraph_update(scene, depsgraph=None):
    if not scene:
        return

    scene_key = scene.as_pointer()
    frame = int(scene.frame_current)

    if _preview_frames.get(scene_key) == frame:
        return

    refresh_preview_for_frame(scene)


class JOHAN_OT_create_right_release_markers(bpy.types.Operator):
    bl_idname = "johan.create_right_release_markers"
    bl_label = "Create / Select Right Release Markers"

    def execute(self, context):
        try:
            create_or_select_markers(equipment.RIGHT_ROOT_NAME)
            show_release_preview_at_effect_frame(context)
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class JOHAN_OT_create_left_release_markers(bpy.types.Operator):
    bl_idname = "johan.create_left_release_markers"
    bl_label = "Create / Select Left Release Markers"

    def execute(self, context):
        try:
            create_or_select_markers(equipment.LEFT_ROOT_NAME)
            show_release_preview_at_effect_frame(context, "left_")
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        return {'FINISHED'}


class JOHAN_OT_toggle_release_preview(bpy.types.Operator):
    bl_idname = "johan.toggle_release_preview"
    bl_label = "Toggle Release VFX Preview"

    def execute(self, context):
        context.scene.johan_release_preview = not context.scene.johan_release_preview
        refresh_preview_for_frame(context.scene)
        return {'FINISHED'}


class JOHAN_OT_create_fireball_release_material(bpy.types.Operator):
    bl_idname = "johan.create_fireball_release_material"
    bl_label = "Create Fireball Release Material"
    bl_description = (
        "Create a reusable noisy emissive fireball material and assign it "
        "to this animation"
    )

    action_name: bpy.props.StringProperty()
    settings_prefix: bpy.props.StringProperty(default="")

    def execute(self, context):
        mapping = animation_sets.get_mapping(context.scene, self.action_name)

        if not mapping:
            self.report({'ERROR'}, f"Could not find mapping '{self.action_name}'.")
            return {'CANCELLED'}

        material = create_fireball_material()
        setattr(
            mapping,
            self.settings_prefix + "release_shader_mode",
            'CUSTOM'
        )
        setattr(
            mapping,
            self.settings_prefix + "release_custom_material",
            material
        )
        refresh_preview_for_frame(context.scene)
        self.report({'INFO'}, f"Assigned '{material.name}'.")
        return {'FINISHED'}


classes = (
    JOHAN_OT_create_right_release_markers,
    JOHAN_OT_create_left_release_markers,
    JOHAN_OT_toggle_release_preview,
    JOHAN_OT_create_fireball_release_material,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)

    bpy.types.Scene.johan_release_preview = bpy.props.BoolProperty(
        name="Preview Release VFX", default=defaults.RELEASE_EFFECT_PREVIEW
    )

    if on_frame_change not in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.append(on_frame_change)

    if on_depsgraph_update not in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.append(on_depsgraph_update)


def unregister():
    clear_preview()

    if on_frame_change in bpy.app.handlers.frame_change_post:
        bpy.app.handlers.frame_change_post.remove(on_frame_change)

    if on_depsgraph_update in bpy.app.handlers.depsgraph_update_post:
        bpy.app.handlers.depsgraph_update_post.remove(on_depsgraph_update)

    _preview_frames.clear()

    if hasattr(bpy.types.Scene, "johan_release_preview"):
        del bpy.types.Scene.johan_release_preview

    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
