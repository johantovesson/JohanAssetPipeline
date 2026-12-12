bl_info = {
    "name": "Johan Asset Pipeline",
    "author": "Johan",
    "version": (0, 78, 7),
    "blender": (5, 0, 0),
    "location": "3D View > Sidebar > Johan Pipeline",
    "description": (
        "Automated character animation "
        "and sprite production pipeline"
    ),
    "category": "Animation",
}

import bpy
import importlib
import os

from . import animations
from . import animation_sets
from . import animation_import
from . import attack_metadata
from . import character
from . import corrections
from . import equipment
from . import grounding
from . import materials
from . import paths
from . import pipeline
from . import prepare
from . import retarget
from . import rig
from . import release_effects
from . import sprites
from . import trails
from . import validation


# Blender can reload this package while leaving its imported Python modules in
# sys.modules.  Always refresh the implementation modules before registration
# so UI properties and build operators come from the same source revision.
for _module in (
    paths,
    rig,
    validation,
    character,
    materials,
    grounding,
    prepare,
    equipment,
    retarget,
    corrections,
    attack_metadata,
    animation_sets,
    animations,
    animation_import,
    sprites,
    trails,
    release_effects,
    pipeline,
):
    importlib.reload(_module)

del _module


def draw_release_effect(layout, mapping, prefix, label):
    prop = lambda name: prefix + name
    enabled_name = prop("release_effect_enabled")
    shape_name = prop("release_effect_shape")
    row = layout.row(align=True)
    row.prop(mapping, enabled_name, text=label)

    if not getattr(mapping, enabled_name):
        return

    row.prop(mapping, shape_name, text="")
    row.prop(mapping, prop("release_emit_light"), text="Light", toggle=True)
    shape = getattr(mapping, shape_name)

    if (
        shape != 'FIREBALL'
        or getattr(mapping, prop("release_energy_palette")) == 'AUTO'
    ):
        row.prop(mapping, prop("release_effect_color"), text="")

    if shape == 'CONE':
        row.prop(mapping, prop("release_cone_reversed"), text="Reverse")

    timing = layout.row(align=True)
    timing.prop(mapping, prop("release_effect_frame"), text="Frame")
    timing.prop(mapping, prop("release_effect_duration"), text="Duration")
    dimensions = layout.row(align=True)
    dimensions.prop(mapping, prop("release_effect_brightness"), text="Brightness")

    if shape == 'ARC':
        dimensions.prop(
            mapping,
            prop("release_arc_thickness"),
            text="Thickness"
        )
        layout.label(
            text="Curve dimensions come from the four Arc markers",
            icon='EMPTY_AXIS'
        )
    elif shape == 'DISK':
        dimensions.prop(mapping, prop("release_effect_size"), text="Size")
    else:
        if shape == 'FIREBALL':
            dimensions.prop(mapping, prop("release_energy_palette"), text="Palette")
            orb = layout.row(align=True)
            orb.prop(mapping, prop("release_effect_size_start"), text="Orb Start")
            orb.prop(mapping, prop("release_effect_size"), text="Orb Max")
            orb.prop(mapping, prop("release_effect_size_end"), text="Orb End")
            jet = layout.row(align=True)
            jet.prop(mapping, prop("release_cone_length_start"), text="Length Start")
            jet.prop(mapping, prop("release_cone_length"), text="Length Max")
            jet.prop(mapping, prop("release_cone_length_end"), text="Length End")
            peak = layout.row(align=True)
            peak.prop(mapping, prop("release_effect_peak"), text="Reach Max At")
        else:
            dimensions.prop(mapping, prop("release_cone_length"), text="Length")

        dimensions.prop(mapping, prop("release_cone_radius"), text="Start Radius")
        taper = layout.row(align=True)
        taper.prop(mapping, prop("release_cone_radius_2"), text="End Radius")
        taper.prop(mapping, prop("release_cone_curve"), text="Curve")
        taper.prop(
            mapping,
            prop("release_cone_base_roundness"),
            text="Shoulder Smoothness"
        )

    shader = layout.row(align=True)
    shader.prop(mapping, prop("release_shader_mode"), text="Shader")

    if getattr(mapping, prop("release_shader_mode")) == 'CUSTOM':
        shader.prop(mapping, prop("release_custom_material"), text="")

    fireball = shader.operator(
        "johan.create_fireball_release_material",
        text="Fireball Material"
    )
    fireball.action_name = mapping.action_name
    fireball.settings_prefix = prefix


def draw_attack_effects(layout, mapping):
    trail_row = layout.row(align=True)
    trail_row.prop(mapping, "trail_enabled", text="Trail Right")
    trail_row.prop(mapping, "left_trail_enabled", text="Trail Left")
    if mapping.trail_enabled or mapping.left_trail_enabled:
        trail_row.prop(mapping, "trail_color", text="")
        trail_row.prop(mapping, "trail_fade_length", text="Fade")
        trail_row.prop(mapping, "trail_emit_light", text="Light", toggle=True)
        timing_row = layout.row(align=True)
        timing_row.prop(mapping, "trail_start_frame", text="Start")
        timing_row.prop(mapping, "trail_duration", text="Duration")
        style_row = layout.row(align=True)
        style_row.prop(mapping, "trail_core_brightness", text="Core")
        style_row.prop(mapping, "trail_edge_softness", text="Soft")
        style_row.prop(mapping, "trail_noise", text="Breakup")
        shader_row = layout.row(align=True)
        shader_row.prop(mapping, "trail_shader_mode", text="Shader")
        if mapping.trail_shader_mode == 'CUSTOM':
            shader_row.prop(mapping, "trail_custom_material", text="")
        magic = shader_row.operator("johan.create_magic_trail_material", text="Magic Slash Material")
        magic.action_name = mapping.action_name
    draw_release_effect(layout, mapping, "", "Right Effect")
    draw_release_effect(layout, mapping, "left_", "Left Effect")


def draw_workflow_header(layout, step, title, icon, description):
    row = layout.row(align=True)
    row.label(text=f"{step}. {title}", icon=icon)
    layout.label(text=description, icon='BLANK1')


class JOHAN_PT_asset_pipeline(
    bpy.types.Panel
):
    bl_label = (
        "Johan Asset Pipeline"
    )

    bl_idname = (
        "JOHAN_PT_asset_pipeline"
    )

    bl_space_type = (
        "VIEW_3D"
    )

    bl_region_type = (
        "UI"
    )

    bl_category = (
        "Johan Pipeline"
    )

    def draw(
        self,
        context
    ):
        layout = (
            self.layout
        )

        layout.label(
            text="Johan Asset Pipeline 0.78.7",
            icon='INFO'
        )

        scene = (
            context.scene
        )

        pipeline_settings = (
            scene.johan_pipeline_settings
        )

        target = (
            pipeline.get_detected_character()
        )

        #
        # READINESS
        #
        ready_box = (
            layout.box()
        )

        (
            ready,
            issues
        ) = pipeline.get_readiness(
            scene
        )

        if ready:
            ready_box.label(
                text="Ready to render",
                icon='CHECKMARK'
            )

        else:
            ready_box.label(
                text="Setup incomplete",
                icon='ERROR'
            )

            for issue in issues[:4]:
                ready_box.label(
                    text=issue,
                    icon='DOT'
                )

            if len(issues) > 4:
                ready_box.label(
                    text=(
                        f"+ {len(issues) - 4} more"
                    )
                )

        #
        # CHARACTER
        #
        box = (
            layout.box()
        )

        draw_workflow_header(box, 1, "Character", 'OUTLINER_OB_ARMATURE', "Import and prepare one supported humanoid rig.")

        if target:
            rig_type = (
                rig.get_rig_type(
                    target
                )
            )

            box.label(
                text=(
                    f"{target.name}: "
                    f"{rig.get_rig_display_name(target)}"
                ),
                icon=(
                    'CHECKMARK'
                    if rig_type != rig.RIG_UNKNOWN
                    else 'ERROR'
                )
            )

            if (
                target.name != rig.ARMATURE_NAME
                or (
                    rig_type == rig.RIG_MESHY
                    and not target.get("johan_character_prepared", False)
                )
            ):
                box.operator(
                    "johan.adopt_detected_character",
                    text=(
                        "Adopt and Prepare Meshy Character"
                        if rig_type == rig.RIG_MESHY
                        else "Adopt Detected Character"
                    ),
                    icon='ARMATURE_DATA'
                )

            row = (
                box.row(
                    align=True
                )
            )

            if (
                target.data.pose_position
                == 'POSE'
            ):
                row.label(
                    text="Position: Pose",
                    icon='POSE_HLT'
                )

                row.operator(
                    "johan.toggle_pose_rest",
                    text="Show Rest"
                )

            else:
                row.label(
                    text="Position: Rest",
                    icon='ARMATURE_DATA'
                )

                row.operator(
                    "johan.toggle_pose_rest",
                    text="Show Pose"
                )

        else:
            supported = (
                pipeline.find_supported_armatures()
            )

            if len(supported) == 0:
                box.operator(
                    "johan.setup_mixamo_character",
                    text="Import and Set Up Humanoid",
                    icon='IMPORT'
                )

            else:
                box.label(
                    text=(
                        f"{len(supported)} "
                        f"supported armatures found"
                    ),
                    icon='ERROR'
                )

        #
        # EQUIPMENT
        #
        box = (
            layout.box()
        )

        draw_workflow_header(box, 2, "Equipment", 'TOOL_SETTINGS', "Choose optional right- and left-hand equipment.")

        #
        # RIGHT
        #
        row = (
            box.row(
                align=True
            )
        )

        right_equipment_name = os.path.basename(pipeline_settings.right_equipment) if pipeline_settings.right_equipment else "<Not Selected>"
        row.label(text=f"Right hand: {right_equipment_name}", icon='TRIA_RIGHT')

        row.operator(
            "johan.choose_right_equipment",
            text="Browse",
            icon='FILE_FOLDER'
        )

        row.operator(
            "johan.import_right_equipment_slot",
            text="Import",
            icon='IMPORT'
        )

        right_root = (
            bpy.data.objects.get(
                equipment.RIGHT_ROOT_NAME
            )
        )

        if right_root:
            row = (
                box.row(
                    align=True
                )
            )

            source = (
                right_root.get(
                    "johan_equipment_source",
                    ""
                )
            )

            row.label(
                text=(
                    "RIGHT_ROOT"
                    + (
                        f": {os.path.basename(source)}"
                        if source
                        else ""
                    )
                ),
                icon='CHECKMARK'
            )

            row.operator(
                "johan.record_attach_right_slot",
                text="Attach to Hand",
                icon='CONSTRAINT_BONE'
            )

            row = (
                box.row(
                    align=True
                )
            )

            row.label(
                text="Right Trail"
            )

            row.operator(
                "johan.create_right_trail_markers",
                text="Create / Select Markers"
            )

            row = box.row(align=True)
            row.label(text="Right Release")
            row.operator(
                "johan.create_right_release_markers",
                text="Create / Select Markers"
            )

        #
        # LEFT
        #
        row = (
            box.row(
                align=True
            )
        )

        left_equipment_name = os.path.basename(pipeline_settings.left_equipment) if pipeline_settings.left_equipment else "<Not Selected>"
        row.label(text=f"Left hand: {left_equipment_name}", icon='TRIA_LEFT')

        row.operator(
            "johan.choose_left_equipment",
            text="Browse",
            icon='FILE_FOLDER'
        )

        row.operator(
            "johan.import_left_equipment_slot",
            text="Import",
            icon='IMPORT'
        )

        left_root = (
            bpy.data.objects.get(
                equipment.LEFT_ROOT_NAME
            )
        )

        if left_root:
            row = (
                box.row(
                    align=True
                )
            )

            source = (
                left_root.get(
                    "johan_equipment_source",
                    ""
                )
            )

            row.label(
                text=(
                    "LEFT_ROOT"
                    + (
                        f": {os.path.basename(source)}"
                        if source
                        else ""
                    )
                ),
                icon='CHECKMARK'
            )

            row.operator(
                "johan.record_attach_left_slot",
                text="Attach to Hand",
                icon='CONSTRAINT_BONE'
            )

            row = (
                box.row(
                    align=True
                )
            )

            row.label(
                text="Left Trail"
            )

            row.operator(
                "johan.create_left_trail_markers",
                text="Create / Select Markers"
            )

            row = box.row(align=True)
            row.label(text="Left Release")
            row.operator(
                "johan.create_left_release_markers",
                text="Create / Select Markers"
            )

        #
        # ANIMATIONS
        #
        box = (
            layout.box()
        )

        draw_workflow_header(box, 3, "Animations", 'ACTION', "Map source clips, preview them, then build the active set.")

        row = (
            box.row(
                align=True
            )
        )

        row.operator(
            "johan.refresh_animation_library",
            text="Refresh Library",
            icon='FILE_REFRESH'
        )

        row.operator(
            "johan.auto_map_animations",
            text="Auto-Map Missing",
            icon='LINKED'
        )

        box.operator('johan.import_character_animations', text='Import From Character...', icon='APPEND_BLEND')

        active_mapping = None
        if target and target.animation_data and target.animation_data.action:
            active_mapping = animation_sets.get_mapping(
                scene,
                target.animation_data.action.name
            )

        transform_box = box.box()
        transform_box.label(text="Current Animation Transform")
        if active_mapping:
            transform_box.label(
                text=f"Current: {active_mapping.display_name}",
                icon='ACTION'
            )
            transform_row = transform_box.row(align=True)
            transform_row.prop(
                active_mapping,
                "mirror_animation",
                text="Mirror Left / Right",
                toggle=True
            )
            transform_row.prop(
                active_mapping,
                "reverse_animation",
                text="Play Reverse",
                toggle=True
            )
            transform_row.prop(
                active_mapping,
                "rotation_degrees",
                text="Facing °"
            )
            apply_transform = transform_box.operator(
                "johan.apply_current_animation_transform",
                text="Apply to Current Animation",
                icon='FILE_REFRESH'
            )
        else:
            transform_box.label(
                text="Preview a built animation to edit its transform",
                icon='INFO'
            )

        if not animation_sets.mappings_initialized(
            scene
        ):
            box.label(
                text="Initializing mappings...",
                icon='INFO'
            )

        else:
            box.label(
                text=(
                    f"Library: "
                    f"{len(scene.johan_animation_items)} FBX files"
                )
            )

            for mapping in scene.johan_animation_mappings:
                mapping_box = (
                    box.box()
                )

                row = (
                    mapping_box.row(
                        align=True
                    )
                )

                row.prop(
                    mapping,
                    "enabled",
                    text=""
                )

                row.label(
                    text=mapping.display_name
                )

                row.prop(mapping, "playback", text="")

                row.prop(mapping, "animation_speed", text="Speed")

                built_action = bpy.data.actions.get(mapping.action_name)
                active_row = row.row(align=True)
                active_row.enabled = built_action is not None
                set_active = active_row.operator(
                    "johan.set_active_animation",
                    text="Preview",
                    icon='PLAY'
                )
                set_active.action_name = mapping.action_name

                if animation_sets.mapping_has_source(mapping):
                    if mapping.source_kind == 'ACTION' and mapping.source_action:
                        source_name = f"This File / {mapping.source_action.name}"
                    else:
                        source_name = (
                            os.path.splitext(
                                os.path.basename(
                                    mapping.source_path
                                )
                            )[0]
                        )

                else:
                    source_name = (
                        "<Not Assigned>"
                    )

                row = (
                    mapping_box.row(
                        align=True
                    )
                )

                row.label(
                    text=source_name
                )

                choose = row.operator(
                    "johan.choose_animation",
                    text="Choose",
                    icon='FILEBROWSER'
                )

                choose.action_name = (
                    mapping.action_name
                )

                if animation_sets.mapping_has_source(mapping):
                    rebuild = row.operator(
                        "johan.rebuild_animation",
                        text="",
                        icon='FILE_REFRESH'
                    )

                    rebuild.action_name = (
                        mapping.action_name
                    )

                    if bpy.data.actions.get(mapping.action_name):
                        save_source = row.operator(
                            "johan.save_built_animation_as_source",
                            text="Save Source"
                        )
                        save_source.action_name = mapping.action_name

                    clear = row.operator(
                        "johan.clear_animation_mapping",
                        text="",
                        icon='X'
                    )

                    clear.action_name = (
                        mapping.action_name
                    )

                    action = (
                        bpy.data.actions.get(
                            mapping.action_name
                        )
                    )

                    if (
                        action
                        and action.get(
                            "johan_generated_animation",
                            False
                        )
                    ):
                        mapping_box.label(
                            text=(
                                f"Built: "
                                f"{mapping.action_name} "
                                f"("
                                f"{int(round(action.frame_range[0]))}"
                                f"–"
                                f"{int(round(action.frame_range[1]))}"
                                f")"
                            ),
                            icon='CHECKMARK'
                        )

                if animation_sets.mapping_has_source(mapping) and mapping.action_name in {"Attack1", "Attack2", "Attack3"}:
                    draw_attack_effects(mapping_box, mapping)

                if (
                    animation_sets.mapping_has_source(mapping)
                    and mapping.action_name in attack_metadata.ATTACK_ACTIONS
                ):
                    attack_metadata.draw(mapping_box, mapping)

            box.separator()

            build_row = (
                box.row()
            )

            build_row.scale_y = (
                1.3
            )

            update_all = build_row.operator(
                "johan.build_active_animations",
                text="Build Changed",
                icon='ARMATURE_DATA'
            )

            force_all = build_row.operator(
                "johan.rebuild_all_animations",
                text="Rebuild Everything",
                icon='FILE_REFRESH'
            )

            box.label(
                text=(
                    "Choosing an animation builds it "
                    "and selects it for preview."
                ),
                icon='INFO'
            )

        #
        # SPRITE SETTINGS
        #
        box = (
            layout.box()
        )

        draw_workflow_header(box, 4, "Sprite Output", 'IMAGE_DATA', "Choose output, resolution, sampling, collider, and lighting settings.")

        if not hasattr(scene, "johan_sprite_settings"):
            box.label(
                text="Sprite settings failed to register; restart Blender",
                icon='ERROR'
            )
            return

        sprite_settings = (
            scene.johan_sprite_settings
        )

        box.prop(
            sprite_settings,
            "atlas_group"
        )

        box.prop(
            sprite_settings,
            "sprite_output_folder"
        )

        row = (
            box.row(
                align=True
            )
        )

        row.prop(
            sprite_settings,
            "cell_width"
        )

        row.prop(
            sprite_settings,
            "cell_height"
        )

        row = (
            box.row(
                align=True
            )
        )

        row.prop(
            sprite_settings,
            "character_pixel_height"
        )

        row.prop(
            sprite_settings,
            "frame_step"
        )

        box.prop(
            sprite_settings,
            "locomotion_frame_step"
        )

        box.prop(
            sprite_settings,
            "collider_radius_ratio"
        )

        lighting = (
            box.box()
        )

        lighting.label(text="Lighting", icon='LIGHT_SUN')

        row = (
            lighting.row(
                align=True
            )
        )

        row.prop(
            sprite_settings,
            "light_strength"
        )

        row.prop(
            sprite_settings,
            "world_strength"
        )

        lighting.prop(
            sprite_settings,
            "lighting_contrast"
        )

        box.prop(
            pipeline_settings,
            "export_glb"
        )

        #
        # RENDER
        #
        layout.separator()

        render_box = (
            layout.box()
        )

        draw_workflow_header(render_box, 5, "Render", 'RENDER_ANIMATION', "Validate the setup and export all enabled sprite sheets.")

        row = (
            render_box.row()
        )

        row.scale_y = (
            2.0
        )

        row.enabled = (
            ready
        )

        row.operator(
            "johan.render_character",
            text="RENDER ENABLED ANIMATIONS",
            icon='RENDER_ANIMATION'
        )

        socket_row = render_box.row()
        socket_row.enabled = ready
        socket_row.operator(
            "johan.export_projectile_sockets",
            text="EXPORT PROJECTILE SOCKETS",
            icon='EMPTY_AXIS'
        )

        if ready:
            render_box.label(
                text=(
                    "Prepare → Attach → Build → Render"
                )
            )

        else:
            render_box.label(
                text=(
                    "Resolve the items above first"
                ),
                icon='INFO'
            )

        #
        # ADVANCED
        #
        layout.separator()

        layout.prop(
            pipeline_settings,
            "show_advanced",
            text="Advanced Tools",
            icon='PREFERENCES',
            toggle=True
        )

        if pipeline_settings.show_advanced:
            box = (
                layout.box()
            )

            box.label(
                text="Character Tools"
            )

            box.operator(
                "johan.import_mixamo_character",
                text="Import Mixamo Character Only"
            )

            box.operator(
                "johan.prepare_mixamo_character",
                text="Prepare Mixamo Character"
            )

            box.operator(
                "johan.restore_source_materials",
                text="Restore Materials"
            )

            box.operator(
                "johan.ground_character",
                text="Ground Character"
            )

            box = (
                layout.box()
            )

            box.label(
                text="Equipment Tools"
            )

            box.operator(
                "johan.detach_right_equipment",
                text="Detach RIGHT_ROOT"
            )

            box.operator(
                "johan.detach_left_equipment",
                text="Detach LEFT_ROOT"
            )

            box.operator(
                "johan.attach_all_equipment",
                text="Attach All Equipment"
            )

            box.operator(
                "johan.detach_all_equipment",
                text="Detach All Equipment"
            )

            if target and target.animation_data and target.animation_data.action:
                action = target.animation_data.action
                correction_bones = corrections.get_action_correction_bone_names(
                    target,
                    action.name
                )
                box = layout.box()
                box.label(text=f"Bone Corrections: {action.name}")
                if correction_bones:
                    box.label(
                        text=(
                            f"Stored ({len(correction_bones)}): "
                            + ", ".join(correction_bones)
                        ),
                        icon='CHECKMARK'
                    )
                else:
                    box.label(
                        text="Pose Mode: rotate and select one or more bones",
                        icon='INFO'
                    )
                row = box.row(align=True)
                row.operator("johan.record_selected_bone_corrections", text="Record Selected Bones")
                row.operator("johan.clear_action_bone_corrections", text="Clear All")
                row = box.row(align=True)
                row.operator("johan.record_right_wrist_correction", text="Record Right")
                row.operator("johan.clear_right_wrist_correction", text="Clear Right")
                row = box.row(align=True)
                row.operator("johan.record_left_wrist_correction", text="Record Left")
                row.operator("johan.clear_left_wrist_correction", text="Clear Left")

            if (
                target
                and rig.get_rig_type(
                    target
                )
                == rig.RIG_SORCERESS
            ):
                box = (
                    layout.box()
                )

                box.label(
                    text="Retargeting"
                )

                box.operator(
                    "johan.restore_retarget_setup",
                    text="Restore Retarget Setup"
                )

            box = (
                layout.box()
            )

            box.label(
                text="Sprite Tools"
            )

            box.operator(
                "johan.toggle_release_preview",
                text=(
                    "Disable Release VFX Preview"
                    if scene.johan_release_preview
                    else "Enable Release VFX Preview"
                ),
                icon=(
                    'HIDE_OFF'
                    if scene.johan_release_preview
                    else 'HIDE_ON'
                )
            )

            box.prop(
                sprite_settings,
                "camera_elevation_degrees"
            )

            box.prop(
                sprite_settings,
                "direction_offset_degrees"
            )

            box.prop(
                sprite_settings,
                "vertical_aim_offset"
            )

            if animation_sets.mappings_initialized(
                scene
            ):
                box.operator(
                    "johan.render_sprite_sheets",
                    text="Render Sprite Sheets Only"
                )


classes = (
    JOHAN_PT_asset_pipeline,
)


def register():
    paths.register()
    rig.register()
    validation.register()
    character.register()
    materials.register()
    grounding.register()
    prepare.register()
    equipment.register()
    retarget.register()
    corrections.register()
    animation_sets.register()
    animations.register()
    animation_import.register()
    attack_metadata.register()
    sprites.register()
    trails.register()
    release_effects.register()
    pipeline.register()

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

    pipeline.unregister()
    release_effects.unregister()
    trails.unregister()
    sprites.unregister()
    animation_import.unregister()
    attack_metadata.unregister()
    animations.unregister()
    animation_sets.unregister()
    corrections.unregister()
    retarget.unregister()
    equipment.unregister()
    prepare.unregister()
    grounding.unregister()
    materials.unregister()
    character.unregister()
    validation.unregister()
    rig.unregister()
    paths.unregister()
