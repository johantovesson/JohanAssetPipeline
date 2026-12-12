import bpy
import math

from mathutils import Matrix, Vector


TRAIL_INNER_NAME = "TRAIL_INNER"
TRAIL_OUTER_NAME = "TRAIL_OUTER"

TRAIL_ROLE_PROP = "johan_trail_role"
TRAIL_ROOT_PROP = "johan_trail_root"

TRAIL_ROLE_INNER = "INNER"
TRAIL_ROLE_OUTER = "OUTER"

TRAIL_MATERIAL_NAME = "__JOHAN_TRAIL_MATERIAL"
MAGIC_TRAIL_MATERIAL_NAME = "Johan Magic Slash"
TRAIL_COLOR_ATTRIBUTE = "TrailColor"
TRAIL_STRENGTH_ATTRIBUTE = "TrailStrength"


def get_equipment_meshes(root):
    return [
        obj
        for obj in root.children_recursive
        if obj.type == 'MESH'
    ]


def get_equipment_local_bounds(root):
    points = []

    root_inverse = (
        root.matrix_world.inverted()
    )

    for obj in get_equipment_meshes(
        root
    ):
        for corner in obj.bound_box:
            world = (
                obj.matrix_world
                @ Vector(corner)
            )

            points.append(
                root_inverse
                @ world
            )

    if not points:
        return (
            None,
            None
        )

    minimum = Vector((
        min(
            point.x
            for point in points
        ),
        min(
            point.y
            for point in points
        ),
        min(
            point.z
            for point in points
        ),
    ))

    maximum = Vector((
        max(
            point.x
            for point in points
        ),
        max(
            point.y
            for point in points
        ),
        max(
            point.z
            for point in points
        ),
    ))

    return (
        minimum,
        maximum
    )


def get_marker(
    root,
    role
):
    #
    # Preferred:
    #
    # Locate using the Johan role property. This also allows Blender to
    # rename a second pair to TRAIL_INNER.001 / TRAIL_OUTER.001 without
    # breaking trail detection.
    #
    for obj in root.children_recursive:
        if obj.type != 'EMPTY':
            continue

        if (
            obj.get(
                TRAIL_ROLE_PROP,
                ""
            )
            == role
        ):
            return obj

    #
    # Fallback:
    #
    # Accept manually-created empties named TRAIL_INNER / TRAIL_OUTER.
    #
    expected_name = (
        TRAIL_INNER_NAME
        if role == TRAIL_ROLE_INNER
        else TRAIL_OUTER_NAME
    )

    for obj in root.children_recursive:
        if obj.type != 'EMPTY':
            continue

        if not obj.name.startswith(
            expected_name
        ):
            continue

        obj[
            TRAIL_ROLE_PROP
        ] = role

        obj[
            TRAIL_ROOT_PROP
        ] = root.name

        return obj

    return None


def get_trail_pairs(include_right=True, include_left=True):
    from . import equipment

    pairs = []

    root_names = []
    if include_right:
        root_names.append(equipment.RIGHT_ROOT_NAME)
    if include_left:
        root_names.append(equipment.LEFT_ROOT_NAME)

    for root_name in root_names:
        root = bpy.data.objects.get(
            root_name
        )

        if not root:
            continue

        inner = get_marker(
            root,
            TRAIL_ROLE_INNER
        )

        outer = get_marker(
            root,
            TRAIL_ROLE_OUTER
        )

        if (
            inner
            and outer
        ):
            pairs.append((
                root,
                inner,
                outer,
            ))

    return pairs


def create_empty_marker(
    root,
    name,
    role,
    local_position
):
    marker = bpy.data.objects.new(
        name,
        None
    )

    bpy.context.collection.objects.link(
        marker
    )

    marker.empty_display_type = (
        'SPHERE'
    )

    marker.empty_display_size = (
        0.05
    )

    marker.show_in_front = (
        True
    )

    marker.hide_render = (
        True
    )

    marker.parent = (
        root
    )

    marker.matrix_parent_inverse = (
        Matrix.Identity(4)
    )

    marker.location = (
        local_position
    )

    marker[
        TRAIL_ROLE_PROP
    ] = role

    marker[
        TRAIL_ROOT_PROP
    ] = root.name

    return marker


def create_or_select_trail_markers(
    root_name
):
    root = bpy.data.objects.get(
        root_name
    )

    if not root:
        raise RuntimeError(
            f"Could not find equipment root "
            f"'{root_name}'."
        )

    inner = get_marker(
        root,
        TRAIL_ROLE_INNER
    )

    outer = get_marker(
        root,
        TRAIL_ROLE_OUTER
    )

    #
    # If a marker pair does not exist, create a reasonable first guess.
    #
    # We use the longest equipment dimension because for swords, spears,
    # axes and most other weapons this generally corresponds to the weapon's
    # striking radius.
    #
    if (
        not inner
        or not outer
    ):
        (
            minimum,
            maximum
        ) = get_equipment_local_bounds(
            root
        )

        if (
            minimum is None
            or maximum is None
        ):
            raise RuntimeError(
                f"'{root_name}' contains no mesh geometry "
                f"for trail marker placement."
            )

        extents = (
            maximum
            - minimum
        )

        center = (
            minimum
            + maximum
        ) * 0.5

        axis = max(
            range(3),
            key=lambda index: extents[index]
        )

        inner_position = (
            center.copy()
        )

        outer_position = (
            center.copy()
        )

        inner_position[
            axis
        ] = minimum[
            axis
        ]

        outer_position[
            axis
        ] = maximum[
            axis
        ]

        if not inner:
            inner = (
                create_empty_marker(
                    root,
                    TRAIL_INNER_NAME,
                    TRAIL_ROLE_INNER,
                    inner_position
                )
            )

        if not outer:
            outer = (
                create_empty_marker(
                    root,
                    TRAIL_OUTER_NAME,
                    TRAIL_ROLE_OUTER,
                    outer_position
                )
            )

        bpy.context.view_layer.update()

    #
    # Select both markers after creation so they are immediately visible
    # and ready for editing.
    #
    bpy.ops.object.select_all(
        action='DESELECT'
    )

    inner.select_set(
        True
    )

    outer.select_set(
        True
    )

    bpy.context.view_layer.objects.active = (
        outer
    )

    return (
        inner,
        outer
    )


def sample_trail_paths(
    action,
    marker_pairs,
    last_frame,
    first_frame=None
):
    if not marker_pairs:
        return []

    scene = (
        bpy.context.scene
    )
    original_frame = int(scene.frame_current)

    action_start = int(
        round(
            action.frame_range[0]
        )
    )

    last_frame = max(
        action_start,
        int(last_frame)
    )

    sample_start = action_start

    if first_frame is not None:
        sample_start = max(
            action_start,
            int(first_frame)
        )

    #
    # One dictionary for each weapon pair:
    #
    # frame -> (inner_world_position, outer_world_position)
    #
    paths = [
        {}
        for pair in marker_pairs
    ]

    try:
        for frame in range(
            sample_start,
            last_frame + 1
        ):
            scene.frame_set(
                frame
            )

            bpy.context.view_layer.update()

            for (
                pair_index,
                (
                    root,
                    inner,
                    outer
                )
            ) in enumerate(
                marker_pairs
            ):
                paths[
                    pair_index
                ][
                    frame
                ] = (
                    inner.matrix_world.translation.copy(),
                    outer.matrix_world.translation.copy(),
                )

    finally:
        if scene.frame_current != original_frame:
            scene.frame_set(original_frame)
            bpy.context.view_layer.update()

    return paths


def create_trail_material():
    material = (
        bpy.data.materials.get(
            TRAIL_MATERIAL_NAME
        )
    )

    if not material:
        material = (
            bpy.data.materials.new(
                TRAIL_MATERIAL_NAME
            )
        )

    material.use_nodes = (
        True
    )

    #
    # Blender 5 uses surface_render_method.
    #
    # Keep the legacy fallback harmless in case this file is inspected or
    # opened in an older Blender version.
    #
    if hasattr(
        material,
        "surface_render_method"
    ):
        material.surface_render_method = (
            'DITHERED'
        )

    elif hasattr(
        material,
        "blend_method"
    ):
        material.blend_method = (
            'HASHED'
        )

    material.use_backface_culling = (
        False
    )

    nodes = (
        material.node_tree.nodes
    )

    links = (
        material.node_tree.links
    )

    nodes.clear()

    output = nodes.new(
        "ShaderNodeOutputMaterial"
    )

    transparent = nodes.new(
        "ShaderNodeBsdfTransparent"
    )

    emission = nodes.new(
        "ShaderNodeEmission"
    )

    attribute = nodes.new(
        "ShaderNodeAttribute"
    )

    strength_attribute = nodes.new(
        "ShaderNodeAttribute"
    )

    mix = nodes.new(
        "ShaderNodeMixShader"
    )

    attribute.attribute_name = (
        TRAIL_COLOR_ATTRIBUTE
    )

    strength_attribute.attribute_name = (
        TRAIL_STRENGTH_ATTRIBUTE
    )

    links.new(
        attribute.outputs[
            "Color"
        ],
        emission.inputs[
            "Color"
        ]
    )

    links.new(
        strength_attribute.outputs[
            "Fac"
        ],
        emission.inputs[
            "Strength"
        ]
    )

    links.new(
        attribute.outputs[
            "Alpha"
        ],
        mix.inputs[
            0
        ]
    )

    links.new(
        transparent.outputs[
            0
        ],
        mix.inputs[
            1
        ]
    )

    links.new(
        emission.outputs[
            0
        ],
        mix.inputs[
            2
        ]
    )

    links.new(
        mix.outputs[
            0
        ],
        output.inputs[
            "Surface"
        ]
    )

    return material


def create_magic_trail_material():
    material = bpy.data.materials.get(MAGIC_TRAIL_MATERIAL_NAME)

    if not material:
        material = bpy.data.materials.new(MAGIC_TRAIL_MATERIAL_NAME)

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
    strength = nodes.new("ShaderNodeAttribute")
    color_value = nodes.new("ShaderNodeRGBToBW")
    color_ramp = nodes.new("ShaderNodeValToRGB")
    coordinates = nodes.new("ShaderNodeTexCoord")
    noise = nodes.new("ShaderNodeTexNoise")
    noise_range = nodes.new("ShaderNodeMapRange")
    emission_strength = nodes.new("ShaderNodeMath")
    alpha_noise = nodes.new("ShaderNodeMath")
    mix = nodes.new("ShaderNodeMixShader")

    color.attribute_name = TRAIL_COLOR_ATTRIBUTE
    color.label = "Trail Bands"
    strength.attribute_name = TRAIL_STRENGTH_ATTRIBUTE
    strength.label = "Trail Brightness"
    color_value.label = "Band Position"
    color_ramp.name = "Magic Slash Color Ramp"
    color_ramp.label = "EDIT MAGIC SLASH COLORS"
    noise.label = "Magic Breakup"
    noise.noise_dimensions = '4D'
    noise.inputs["Scale"].default_value = 7.0
    noise.inputs["Detail"].default_value = 4.0
    noise.inputs["Roughness"].default_value = 0.72
    noise.inputs["W"].default_value = 0.4
    noise_range.label = "Breakup Range"
    noise_range.inputs["From Min"].default_value = 0.0
    noise_range.inputs["From Max"].default_value = 1.0
    noise_range.inputs["To Min"].default_value = 0.32
    noise_range.inputs["To Max"].default_value = 1.45
    emission_strength.operation = 'MULTIPLY'
    alpha_noise.operation = 'MULTIPLY'

    ramp = color_ramp.color_ramp
    ramp.interpolation = 'EASE'
    ramp.elements[0].position = 0.02
    ramp.elements[0].color = (0.08, 0.001, 0.0, 1.0)
    orange = ramp.elements.new(0.34)
    orange.color = (1.0, 0.035, 0.001, 1.0)
    yellow = ramp.elements.new(0.66)
    yellow.color = (1.0, 0.42, 0.008, 1.0)
    ramp.elements[-1].position = 0.94
    ramp.elements[-1].color = (1.0, 0.95, 0.30, 1.0)

    coordinates.location = (-900, 180)
    noise.location = (-680, 180)
    noise_range.location = (-440, 180)
    strength.location = (-440, -20)
    color.location = (-440, -260)
    color_value.location = (-190, -270)
    color_ramp.location = (30, -300)
    emission_strength.location = (-150, 80)
    alpha_noise.location = (70, -70)
    emission.location = (320, 100)
    transparent.location = (320, 310)
    mix.location = (560, 180)
    output.location = (790, 180)

    links.new(coordinates.outputs["Generated"], noise.inputs["Vector"])
    links.new(noise.outputs["Fac"], noise_range.inputs["Value"])
    links.new(strength.outputs["Fac"], emission_strength.inputs[0])
    links.new(noise_range.outputs["Result"], emission_strength.inputs[1])
    links.new(color.outputs["Color"], color_value.inputs["Color"])
    links.new(color_value.outputs["Val"], color_ramp.inputs["Fac"])
    links.new(color_ramp.outputs["Color"], emission.inputs["Color"])
    links.new(emission_strength.outputs[0], emission.inputs["Strength"])
    links.new(color.outputs["Alpha"], alpha_noise.inputs[0])
    links.new(noise_range.outputs["Result"], alpha_noise.inputs[1])
    links.new(alpha_noise.outputs[0], mix.inputs[0])
    links.new(transparent.outputs[0], mix.inputs[1])
    links.new(emission.outputs[0], mix.inputs[2])
    links.new(mix.outputs[0], output.inputs["Surface"])
    return material


def create_trail_mesh_object(
    marker_samples,
    color,
    core_brightness,
    edge_softness,
    noise,
    collection,
    custom_material=None,
    name="__JOHAN_TRAIL"
):
    if len(
        marker_samples
    ) < 2:
        return None

    vertices = []
    faces = []
    colors = []
    strengths = []

    sample_count = (
        len(
            marker_samples
        )
    )

    #
    # Seven bands form transparent edges, a saturated outer region and a
    # narrow white-hot core. Keeping the layers in one continuous surface
    # avoids coplanar transparency sorting artifacts in Eevee.
    edge_softness = max(
        0.0,
        min(1.0, float(edge_softness))
    )

    noise = max(
        0.0,
        min(1.0, float(noise))
    )

    glow_inner = 0.92 - 0.22 * edge_softness
    core_edge = 0.42 - 0.14 * edge_softness

    band_positions = (
        -1.0,
        -glow_inner,
        -core_edge,
        0.0,
        core_edge,
        glow_inner,
        1.0,
    )
    #
    for (
        index,
        (
            inner,
            outer
        )
    ) in enumerate(
        marker_samples
    ):
        t = (
            float(index)
            / float(
                sample_count
                - 1
            )
        )

        age_fade = t * t * (3.0 - 2.0 * t)
        breakup = (
            1.0
            - noise
            * (0.15 + 0.85 * (0.5 + 0.5 * math.sin(index * 5.173)))
        )
        taper = 0.08 + 0.92 * (t ** 0.65)
        silhouette = (
            1.0
            + noise * 0.30
            * math.sin(index * 3.731 + 1.9)
        )

        center = (inner + outer) * 0.5
        half_width = (outer - inner) * 0.5 * taper * silhouette

        for band_index, band in enumerate(band_positions):
            vertices.append(tuple(center + half_width * band))

            distance = abs(band)

            if band_index in (0, 6):
                band_alpha = 0.0
                band_color = color[:3]
                strength = 1.0

            elif band_index in (1, 5):
                band_alpha = color[3] * (0.16 + 0.34 * edge_softness)
                band_color = color[:3]
                strength = 1.4

            elif distance > 0.0:
                band_alpha = color[3] * (0.78 + 0.22 * edge_softness)
                band_color = color[:3]
                strength = 2.0

            else:
                band_alpha = color[3]
                band_color = (1.0, 0.96, 0.9)
                strength = max(1.0, float(core_brightness))

            colors.append((
                band_color[0],
                band_color[1],
                band_color[2],
                band_alpha * age_fade * breakup,
            ))
            strengths.append(strength)

    #
    # Connect each successive seven-vertex cross-section with six quads.
    #
    for index in range(
        sample_count - 1
    ):
        base = index * len(band_positions)
        next_base = base + len(band_positions)

        for band_index in range(len(band_positions) - 1):
            faces.append((
                base + band_index,
                base + band_index + 1,
                next_base + band_index + 1,
                next_base + band_index,
            ))

    mesh = (
        bpy.data.meshes.new(
            name
            + "_MESH"
        )
    )

    mesh.from_pydata(
        vertices,
        [],
        faces
    )

    mesh.update()

    color_attribute = (
        mesh.color_attributes.new(
            name=TRAIL_COLOR_ATTRIBUTE,
            type='FLOAT_COLOR',
            domain='POINT'
        )
    )

    for (
        index,
        value
    ) in enumerate(
        colors
    ):
        color_attribute.data[
            index
        ].color = (
            value
        )

    strength_attribute = mesh.attributes.new(
        name=TRAIL_STRENGTH_ATTRIBUTE,
        type='FLOAT',
        domain='POINT'
    )

    for index, value in enumerate(strengths):
        strength_attribute.data[index].value = value

    obj = (
        bpy.data.objects.new(
            name,
            mesh
        )
    )

    collection.objects.link(
        obj
    )

    material = custom_material if custom_material else create_trail_material()

    obj.data.materials.append(
        material
    )

    return obj


def create_trails_from_paths(
    action,
    current_frame,
    fade_frames,
    color,
    core_brightness,
    edge_softness,
    noise,
    collection,
    trail_paths,
    custom_material=None,
    emit_light=True
):
    if not trail_paths:
        return []

    fade_frames = max(
        1,
        int(
            fade_frames
        )
    )

    action_start = int(
        round(
            action.frame_range[0]
        )
    )

    history_start = max(
        action_start,
        current_frame
        - fade_frames
    )

    if (
        current_frame
        <= history_start
    ):
        return []

    result = []

    for (
        pair_index,
        path
    ) in enumerate(
        trail_paths
    ):
        samples = []

        for frame in range(
            history_start,
            current_frame + 1
        ):
            sample = (
                path.get(
                    frame
                )
            )

            if sample:
                samples.append(
                    sample
                )

        obj = (
            create_trail_mesh_object(
                samples,
                color,
                core_brightness,
                edge_softness,
                noise,
                collection,
                custom_material,
                name=(
                    f"__JOHAN_TRAIL_"
                    f"{pair_index}"
                )
            )
        )

        if obj:
            result.append(
                obj
            )

            if emit_light and samples:
                inner, outer = samples[-1]
                light_data = bpy.data.lights.new(
                    f"__JOHAN_TRAIL_LIGHT_{pair_index}_DATA",
                    'POINT'
                )
                light_data.color = color[:3]
                light_data.energy = (
                    defaults.RELEASE_LIGHT_POWER
                    * (float(core_brightness) / max(
                        1.0, defaults.TRAIL_CORE_BRIGHTNESS
                    ))
                )
                light_data.shadow_soft_size = max(
                    0.01,
                    (outer - inner).length * 0.65
                )
                light_data.use_shadow = False
                if hasattr(light_data, "use_custom_distance"):
                    light_data.use_custom_distance = True
                light_data.cutoff_distance = max(
                    defaults.RELEASE_LIGHT_MIN_CUTOFF,
                    (outer - inner).length * defaults.RELEASE_LIGHT_CUTOFF_MULTIPLIER
                )
                light = bpy.data.objects.new(
                    f"__JOHAN_TRAIL_LIGHT_{pair_index}",
                    light_data
                )
                collection.objects.link(light)
                light.location = (inner + outer) * 0.5
                result.append(light)

    return result


class JOHAN_OT_create_right_trail_markers(
    bpy.types.Operator
):
    bl_idname = (
        "johan.create_right_trail_markers"
    )

    bl_label = (
        "Create / Select Right Trail Markers"
    )

    bl_description = (
        "Create TRAIL_INNER and TRAIL_OUTER "
        "under RIGHT_ROOT, or select the existing pair"
    )

    def execute(
        self,
        context
    ):
        from . import equipment

        try:
            create_or_select_trail_markers(
                equipment.RIGHT_ROOT_NAME
            )

        except Exception as e:
            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            "TRAIL_INNER and TRAIL_OUTER "
            "are ready under RIGHT_ROOT."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_create_left_trail_markers(
    bpy.types.Operator
):
    bl_idname = (
        "johan.create_left_trail_markers"
    )

    bl_label = (
        "Create / Select Left Trail Markers"
    )

    bl_description = (
        "Create TRAIL_INNER and TRAIL_OUTER "
        "under LEFT_ROOT, or select the existing pair"
    )

    def execute(
        self,
        context
    ):
        from . import equipment

        try:
            create_or_select_trail_markers(
                equipment.LEFT_ROOT_NAME
            )

        except Exception as e:
            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            "TRAIL_INNER and TRAIL_OUTER "
            "are ready under LEFT_ROOT."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_create_magic_trail_material(bpy.types.Operator):
    bl_idname = "johan.create_magic_trail_material"
    bl_label = "Create Magic Slash Material"
    bl_description = (
        "Create an editable emissive magic slash material and assign it "
        "to this animation"
    )

    action_name: bpy.props.StringProperty()

    def execute(self, context):
        from . import animation_sets

        mapping = animation_sets.get_mapping(context.scene, self.action_name)
        if not mapping:
            self.report({'ERROR'}, f"Could not find mapping '{self.action_name}'.")
            return {'CANCELLED'}

        material = create_magic_trail_material()
        mapping.trail_shader_mode = 'CUSTOM'
        mapping.trail_custom_material = material
        self.report({'INFO'}, f"Assigned '{material.name}'.")
        return {'FINISHED'}


classes = (
    JOHAN_OT_create_right_trail_markers,
    JOHAN_OT_create_left_trail_markers,
    JOHAN_OT_create_magic_trail_material,
)


def register():
    for cls in classes:
        bpy.utils.register_class(
            cls
        )


def unregister():
    for cls in reversed(
        classes
    ):
        bpy.utils.unregister_class(
            cls
        )
