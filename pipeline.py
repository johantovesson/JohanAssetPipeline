import bpy
import os

from . import defaults

from . import animations
from . import animation_sets
from . import equipment
from . import grounding
from . import paths
from . import prepare
from . import rig
from . import sprites


PROP_LAST_EQUIPMENT_FOLDER = "johan_last_equipment_folder"


def normalize_path(filepath):
    if not filepath:
        return ""

    return os.path.normcase(
        os.path.normpath(
            os.path.abspath(
                bpy.path.abspath(
                    filepath
                )
            )
        )
    )


def find_supported_armatures():
    result = []

    for obj in bpy.data.objects:
        if obj.type != 'ARMATURE':
            continue

        rig_type = (
            rig.get_rig_type(
                obj
            )
        )

        if rig_type != rig.RIG_UNKNOWN:
            result.append(
                obj
            )

    return result


def get_detected_character():
    existing = (
        bpy.data.objects.get(
            rig.ARMATURE_NAME
        )
    )

    if (
        existing
        and existing.type == 'ARMATURE'
        and rig.get_rig_type(
            existing
        ) != rig.RIG_UNKNOWN
    ):
        return existing

    candidates = (
        find_supported_armatures()
    )

    if len(candidates) == 1:
        return candidates[0]

    return None


def ensure_character_target():
    existing = (
        bpy.data.objects.get(
            rig.ARMATURE_NAME
        )
    )

    if existing:
        if existing.type != 'ARMATURE':
            raise RuntimeError(
                f"'{rig.ARMATURE_NAME}' exists "
                f"but is not an armature."
            )

        if (
            rig.get_rig_type(
                existing
            )
            == rig.RIG_UNKNOWN
        ):
            raise RuntimeError(
                "'RiggedMesh' does not contain a supported "
                "Mixamo, Meshy, or Sorceress skeleton."
            )

        return existing

    candidates = (
        find_supported_armatures()
    )

    if len(candidates) == 0:
        raise RuntimeError(
            "Could not find a supported character armature."
        )

    if len(candidates) > 1:
        names = ", ".join(
            obj.name
            for obj in candidates
        )

        raise RuntimeError(
            "Multiple supported character armatures were found:\n"
            + names
        )

    target = (
        candidates[0]
    )

    target.name = (
        rig.ARMATURE_NAME
    )

    target.data.name = (
        rig.ARMATURE_NAME
    )

    if (
        "johan_character_prepared"
        not in target
    ):
        target[
            "johan_character_prepared"
        ] = False

    rig.make_active(
        target
    )

    bpy.context.view_layer.update()

    return target


def toggle_pose_rest():
    target = (
        ensure_character_target()
    )

    if (
        target.data.pose_position
        == 'POSE'
    ):
        target.data.pose_position = (
            'REST'
        )

        result = (
            'REST'
        )

    else:
        target.data.pose_position = (
            'POSE'
        )

        result = (
            'POSE'
        )

    bpy.context.view_layer.update()

    return result


def prepare_character_if_needed(
    target
):
    rig_type = (
        rig.get_rig_type(
            target
        )
    )

    if rig_type == rig.RIG_SORCERESS:
        return

    if rig_type == rig.RIG_MESHY:
        prepare.prepare_meshy_character()
        return

    if rig_type != rig.RIG_MIXAMO:
        raise RuntimeError(
            "Unsupported character skeleton."
        )

    if target.get(
        "johan_character_prepared",
        False
    ):
        return

    source_path = (
        paths.get_source_model_path()
    )

    if (
        source_path
        and os.path.isfile(
            source_path
        )
    ):
        prepare.prepare_mixamo_character()

        return

    grounding.ground_character()

    target[
        "johan_character_prepared"
    ] = True


def equipment_source_matches(
    root,
    filepath
):
    if not root:
        return False

    stored = (
        root.get(
            "johan_equipment_source",
            ""
        )
    )

    if not stored:
        return False

    return (
        normalize_path(
            stored
        )
        == normalize_path(
            filepath
        )
    )


def replace_equipment(
    filepath,
    root_name,
    hand_name
):
    filepath = (
        normalize_path(
            filepath
        )
    )

    if not filepath:
        raise RuntimeError(
            "No equipment file selected."
        )

    if not os.path.isfile(
        filepath
    ):
        raise RuntimeError(
            f"Equipment file does not exist:\n"
            f"{filepath}"
        )

    existing = (
        bpy.data.objects.get(
            root_name
        )
    )

    if existing:
        equipment.delete_object_hierarchy(
            existing
        )

    root = (
        equipment.import_equipment(
            filepath,
            root_name,
            hand_name
        )
    )

    #
    # Initial automatic placement is recorded immediately.
    #
    equipment.record_and_attach(
        root_name,
        hand_name
    )

    bpy.context.view_layer.update()

    print(
        f"{root_name}: "
        f"imported, recorded and attached."
    )

    return root


def import_right_equipment_from_slot(
    scene
):
    target = (
        ensure_character_target()
    )

    return replace_equipment(
        scene.johan_pipeline_settings.right_equipment,
        equipment.RIGHT_ROOT_NAME,
        rig.get_right_hand_name(
            target
        )
    )


def import_left_equipment_from_slot(
    scene
):
    target = (
        ensure_character_target()
    )

    return replace_equipment(
        scene.johan_pipeline_settings.left_equipment,
        equipment.LEFT_ROOT_NAME,
        rig.get_left_hand_name(
            target
        )
    )


def record_attach_equipment(
    root_name,
    hand_name
):
    target = (
        ensure_character_target()
    )

    root = (
        bpy.data.objects.get(
            root_name
        )
    )

    if not root:
        raise RuntimeError(
            f"{root_name} does not exist."
        )

    #
    # If already attached, preserve its current world transform,
    # detach it, then record that current placement again.
    #
    # This makes the button useful even after equipment has previously
    # been attached.
    #
    if root.parent:
        equipment.detach_keep_transform(
            root
        )

    bpy.context.view_layer.update()

    equipment.record_and_attach(
        root_name,
        hand_name
    )

    bpy.context.view_layer.update()

    print(
        f"{root_name}: "
        f"placement recorded and attached."
    )

    return root


def record_attach_right_equipment():
    target = (
        ensure_character_target()
    )

    return record_attach_equipment(
        equipment.RIGHT_ROOT_NAME,
        rig.get_right_hand_name(
            target
        )
    )


def record_attach_left_equipment():
    target = (
        ensure_character_target()
    )

    return record_attach_equipment(
        equipment.LEFT_ROOT_NAME,
        rig.get_left_hand_name(
            target
        )
    )


def ensure_equipment_attached(
    target,
    root,
    root_name,
    hand_name
):
    if not root:
        return

    if (
        root.parent == target
        and root.parent_type == 'BONE'
        and root.parent_bone == hand_name
    ):
        return

    if root.parent:
        equipment.detach_keep_transform(
            root
        )

    equipment.record_and_attach(
        root_name,
        hand_name
    )


def prepare_equipment(
    scene,
    target
):
    right_root = (
        bpy.data.objects.get(
            equipment.RIGHT_ROOT_NAME
        )
    )

    left_root = (
        bpy.data.objects.get(
            equipment.LEFT_ROOT_NAME
        )
    )

    ensure_equipment_attached(
        target,
        right_root,
        equipment.RIGHT_ROOT_NAME,
        rig.get_right_hand_name(
            target
        )
    )

    ensure_equipment_attached(
        target,
        left_root,
        equipment.LEFT_ROOT_NAME,
        rig.get_left_hand_name(
            target
        )
    )


def initialize_pipeline_settings(
    scene
):
    if not scene:
        return

    settings = (
        scene.johan_pipeline_settings
    )

    equipment_folder = (
        paths.get_equipment_folder()
    )

    if (
        equipment_folder
        and os.path.isdir(
            equipment_folder
        )
    ):
        folder_path = (
            equipment_folder
            + os.sep
        )

        if not settings.right_equipment:
            settings.right_equipment = (
                folder_path
            )

        if not settings.left_equipment:
            settings.left_equipment = (
                folder_path
            )


def is_equipment_slot_file(
    filepath
):
    filepath = (
        normalize_path(
            filepath
        )
    )

    return bool(
        filepath
        and os.path.isfile(
            filepath
        )
    )


def get_readiness(
    scene
):
    issues = []

    target = (
        get_detected_character()
    )

    if not target:
        issues.append(
            "Character missing"
        )

    if not animation_sets.mappings_initialized(
        scene
    ):
        issues.append(
            "Animation mappings not initialized"
        )

    else:
        enabled = (
            animation_sets.get_enabled_count(
                scene
            )
        )

        unassigned = (
            animation_sets.get_enabled_unassigned(
                scene
            )
        )

        missing_files = (
            animation_sets.get_missing_files(
                scene
            )
        )

        if enabled == 0:
            issues.append(
                "No game actions enabled"
            )

        if unassigned:
            issues.append(
                "Enabled actions missing animation"
            )

        if missing_files:
            issues.append(
                "Mapped animation file missing"
            )

    return (
        len(issues) == 0,
        issues,
    )


def render_character(
    scene
):
    if not bpy.data.filepath:
        raise RuntimeError(
            "Save the .blend file before rendering."
        )

    (
        ready,
        issues
    ) = get_readiness(
        scene
    )

    if not ready:
        raise RuntimeError(
            "Character is not ready:\n"
            + "\n".join(
                f"- {issue}"
                for issue in issues
            )
        )

    target = (
        ensure_character_target()
    )

    prepare_character_if_needed(
        target
    )

    #
    # Rendering always requires Pose Position.
    #
    target.data.pose_position = (
        'POSE'
    )

    bpy.context.view_layer.update()

    prepare_equipment(
        scene,
        target
    )

    (
        action_names,
        output_glb,
        rebuilt_count
    ) = (
        animations.build_mapped_animations(
            scene,
            export=(
                scene.johan_pipeline_settings.export_glb
            )
        )
    )

    sprite_results = (
        sprites.render_selected_sprite_sheets()
    )

    return (
        action_names,
        sprite_results,
        output_glb
    )


class JOHAN_PG_pipeline_settings(
    bpy.types.PropertyGroup
):
    right_equipment: bpy.props.StringProperty(
        name="Right Hand",
        subtype='FILE_PATH',
        default=defaults.RIGHT_EQUIPMENT
    )

    left_equipment: bpy.props.StringProperty(
        name="Left Hand",
        subtype='FILE_PATH',
        default=defaults.LEFT_EQUIPMENT
    )

    export_glb: bpy.props.BoolProperty(
        name="Export GLB",
        default=defaults.EXPORT_GLB
    )

    show_advanced: bpy.props.BoolProperty(
        name="Advanced",
        default=defaults.SHOW_ADVANCED
    )


def get_equipment_picker_folder(scene, current_path):
    last_folder = scene.get(PROP_LAST_EQUIPMENT_FOLDER, "")

    if last_folder and os.path.isdir(last_folder):
        return last_folder

    if current_path:
        absolute_path = bpy.path.abspath(current_path)
        current_folder = absolute_path if os.path.isdir(absolute_path) else os.path.dirname(absolute_path)

        if current_folder and os.path.isdir(current_folder):
            return current_folder

    equipment_folder = paths.get_equipment_folder()

    if equipment_folder and os.path.isdir(equipment_folder):
        return equipment_folder

    return ""


def store_equipment_choice(scene, filepath, property_name):
    absolute_path = os.path.normpath(bpy.path.abspath(filepath))

    if not os.path.isfile(absolute_path):
        raise RuntimeError(f"Equipment file does not exist:\n{absolute_path}")

    if not absolute_path.lower().endswith(".glb"):
        raise RuntimeError("Equipment must be a GLB file.")

    setattr(scene.johan_pipeline_settings, property_name, absolute_path)
    scene[PROP_LAST_EQUIPMENT_FOLDER] = os.path.dirname(absolute_path)


class JOHAN_OT_choose_right_equipment(bpy.types.Operator):
    bl_idname = "johan.choose_right_equipment"
    bl_label = "Choose Right Equipment"
    bl_description = "Choose a GLB for the right-hand equipment slot"

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default=defaults.EQUIPMENT_FILE_FILTER, options={'HIDDEN'})

    def invoke(self, context, event):
        current_path = context.scene.johan_pipeline_settings.right_equipment
        folder = get_equipment_picker_folder(context.scene, current_path)
        self.filepath = os.path.join(folder, os.path.basename(current_path)) if folder else current_path
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            store_equipment_choice(context.scene, self.filepath, "right_equipment")
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        return {'FINISHED'}


class JOHAN_OT_choose_left_equipment(bpy.types.Operator):
    bl_idname = "johan.choose_left_equipment"
    bl_label = "Choose Left Equipment"
    bl_description = "Choose a GLB for the left-hand equipment slot"

    filepath: bpy.props.StringProperty(subtype='FILE_PATH')
    filter_glob: bpy.props.StringProperty(default=defaults.EQUIPMENT_FILE_FILTER, options={'HIDDEN'})

    def invoke(self, context, event):
        current_path = context.scene.johan_pipeline_settings.left_equipment
        folder = get_equipment_picker_folder(context.scene, current_path)
        self.filepath = os.path.join(folder, os.path.basename(current_path)) if folder else current_path
        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            store_equipment_choice(context.scene, self.filepath, "left_equipment")
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        return {'FINISHED'}


class JOHAN_OT_toggle_pose_rest(
    bpy.types.Operator
):
    bl_idname = (
        "johan.toggle_pose_rest"
    )

    bl_label = (
        "Toggle Pose / Rest"
    )

    bl_description = (
        "Toggle RiggedMesh between Pose Position "
        "and Rest Position"
    )

    def execute(
        self,
        context
    ):
        try:
            result = (
                toggle_pose_rest()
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
            f"RiggedMesh: {result} position."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_adopt_detected_character(bpy.types.Operator):
    bl_idname = "johan.adopt_detected_character"
    bl_label = "Adopt Detected Character"
    bl_description = (
        "Rename the sole supported armature to RiggedMesh and prepare it "
        "without replacing its authored materials"
    )

    def execute(self, context):
        try:
            target = ensure_character_target()
            prepare_character_if_needed(target)
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Adopted {rig.get_rig_display_name(target)} character as "
            f"'{target.name}'."
        )
        return {'FINISHED'}


class JOHAN_OT_import_right_equipment_slot(
    bpy.types.Operator
):
    bl_idname = (
        "johan.import_right_equipment_slot"
    )

    bl_label = (
        "Import / Replace Right Equipment"
    )

    def execute(
        self,
        context
    ):
        try:
            root = (
                import_right_equipment_from_slot(
                    context.scene
                )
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
            f"Imported and attached "
            f"'{root.name}'."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_import_left_equipment_slot(
    bpy.types.Operator
):
    bl_idname = (
        "johan.import_left_equipment_slot"
    )

    bl_label = (
        "Import / Replace Left Equipment"
    )

    def execute(
        self,
        context
    ):
        try:
            root = (
                import_left_equipment_from_slot(
                    context.scene
                )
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
            f"Imported and attached "
            f"'{root.name}'."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_record_attach_right_slot(
    bpy.types.Operator
):
    bl_idname = (
        "johan.record_attach_right_slot"
    )

    bl_label = (
        "Record & Attach Right"
    )

    bl_description = (
        "Record the current RIGHT_ROOT placement "
        "and attach it to the right hand"
    )

    def execute(
        self,
        context
    ):
        try:
            root = (
                record_attach_right_equipment()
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
            "Recorded and attached RIGHT_ROOT."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_record_attach_left_slot(
    bpy.types.Operator
):
    bl_idname = (
        "johan.record_attach_left_slot"
    )

    bl_label = (
        "Record & Attach Left"
    )

    bl_description = (
        "Record the current LEFT_ROOT placement "
        "and attach it to the left hand"
    )

    def execute(
        self,
        context
    ):
        try:
            root = (
                record_attach_left_equipment()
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
            "Recorded and attached LEFT_ROOT."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_render_character(
    bpy.types.Operator
):
    bl_idname = (
        "johan.render_character"
    )

    bl_label = (
        "RENDER CHARACTER"
    )

    def execute(
        self,
        context
    ):
        try:
            (
                action_names,
                sprite_results,
                output_glb
            ) = (
                render_character(
                    context.scene
                )
            )

        except Exception as e:
            import traceback

            print()
            print(
                "========================================"
            )
            print(
                "CHARACTER PIPELINE FAILED"
            )
            print(
                "========================================"
            )
            print(
                str(e)
            )
            traceback.print_exc()

            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            f"Rendered "
            f"{len(sprite_results)} "
            f"sprite sheet(s)."
        )

        return {
            'FINISHED'
        }


classes = (
    JOHAN_PG_pipeline_settings,
    JOHAN_OT_toggle_pose_rest,
    JOHAN_OT_adopt_detected_character,
    JOHAN_OT_choose_right_equipment,
    JOHAN_OT_choose_left_equipment,
    JOHAN_OT_import_right_equipment_slot,
    JOHAN_OT_import_left_equipment_slot,
    JOHAN_OT_record_attach_right_slot,
    JOHAN_OT_record_attach_left_slot,
    JOHAN_OT_render_character,
)


def register():
    for cls in classes:
        bpy.utils.register_class(
            cls
        )

    bpy.types.Scene.johan_pipeline_settings = (
        bpy.props.PointerProperty(
            type=JOHAN_PG_pipeline_settings
        )
    )


def unregister():
    if hasattr(
        bpy.types.Scene,
        "johan_pipeline_settings"
    ):
        del bpy.types.Scene.johan_pipeline_settings

    for cls in reversed(
        classes
    ):
        bpy.utils.unregister_class(
            cls
        )
