import bpy
import os

from . import defaults

from . import prepare
from . import rig


def find_imported_mixamo_armature(imported_objects):
    matches = []

    for obj in imported_objects:
        if obj.type != 'ARMATURE':
            continue

        if (
            obj.data.bones.get("mixamorig:Hips")
            and obj.data.bones.get("mixamorig:RightHand")
            and obj.data.bones.get("mixamorig:LeftHand")
        ):
            matches.append(obj)

    if len(matches) == 0:
        raise RuntimeError(
            "Imported file contains no Mixamo armature."
        )

    if len(matches) > 1:
        raise RuntimeError(
            "Imported file contains multiple Mixamo armatures."
        )

    return matches[0]


def remove_object(obj):
    if not obj:
        return

    if obj.name not in bpy.data.objects:
        return

    data = obj.data

    bpy.data.objects.remove(
        obj,
        do_unlink=True
    )

    if not data:
        return

    try:
        if data.users != 0:
            return

        if obj.type == 'LIGHT':
            bpy.data.lights.remove(
                data
            )

        elif obj.type == 'CAMERA':
            bpy.data.cameras.remove(
                data
            )

    except Exception:
        pass


def remove_imported_objects(objects):
    for obj in list(objects):
        if obj.name in bpy.data.objects:
            bpy.data.objects.remove(
                obj,
                do_unlink=True
            )


def remove_imported_non_character_objects(imported_objects):
    for obj in list(imported_objects):
        if obj.name not in bpy.data.objects:
            continue

        if obj.type not in {
            'LIGHT',
            'CAMERA',
        }:
            continue

        print(
            f"Removing imported "
            f"{obj.type.lower()}: "
            f"{obj.name}"
        )

        remove_object(
            obj
        )


def import_fbx_blender5(filepath):
    #
    # Blender 5 native FBX importer.
    #
    # IMPORTANT:
    # Do not use bpy.ops.import_scene.fbx here.
    #
    # That invokes the old Python FBX importer and is the path that
    # currently crashes on:
    #
    # CyclesLightSettings.cast_shadow
    #
    # The character master does not need its embedded animation.
    #
    result = bpy.ops.wm.fbx_import(
        filepath=filepath,
        use_custom_props=True,
        use_custom_props_enum_as_string=True,
        ignore_leaf_bones=False,
        use_anim=False,
        validate_meshes=True
    )

    if 'FINISHED' not in result:
        raise RuntimeError(
            "Blender 5 FBX import did not finish successfully."
        )


def clear_animation_state(armature):
    if not armature.animation_data:
        return

    armature.animation_data.action = (
        None
    )

    for track in armature.animation_data.nla_tracks:
        track.mute = (
            True
        )

    bpy.context.view_layer.update()


def remove_new_unused_actions(actions_before):
    #
    # Character import uses use_anim=False, so normally no Actions are
    # created. Keep this cleanup anyway so a malformed/odd FBX cannot
    # pollute the master .blend with unwanted source Actions.
    #
    for action in list(
        bpy.data.actions
    ):
        if action in actions_before:
            continue

        used = False

        for obj in bpy.data.objects:
            if (
                obj.animation_data
                and obj.animation_data.action == action
            ):
                used = True
                break

        if used:
            continue

        try:
            bpy.data.actions.remove(
                action
            )

        except Exception:
            pass


def import_mixamo_character(filepath):
    filepath = os.path.normpath(
        os.path.abspath(
            filepath
        )
    )

    if not os.path.isfile(
        filepath
    ):
        raise RuntimeError(
            f"Character file does not exist:\n"
            f"{filepath}"
        )

    existing = bpy.data.objects.get(
        rig.ARMATURE_NAME
    )

    if existing:
        raise RuntimeError(
            f"'{rig.ARMATURE_NAME}' already exists.\n\n"
            "Start from a clean project before importing "
            "another character."
        )

    objects_before = set(
        bpy.data.objects
    )

    actions_before = set(
        bpy.data.actions
    )

    imported_objects = []

    try:
        print(
            "Importing character with "
            "Blender 5 native FBX importer..."
        )

        import_fbx_blender5(
            filepath
        )

        imported_objects = [
            obj
            for obj in bpy.data.objects
            if obj not in objects_before
        ]

        if not imported_objects:
            raise RuntimeError(
                "FBX import produced no objects."
            )

        armature = (
            find_imported_mixamo_armature(
                imported_objects
            )
        )

        remove_imported_non_character_objects(
            imported_objects
        )

        clear_animation_state(
            armature
        )

        remove_new_unused_actions(
            actions_before
        )

        old_name = (
            armature.name
        )

        armature.name = (
            rig.ARMATURE_NAME
        )

        armature.data.name = (
            rig.ARMATURE_NAME
        )

        armature[
            "johan_character_source"
        ] = filepath

        armature[
            "johan_character_prepared"
        ] = False

        armature.data.pose_position = (
            'POSE'
        )

        rig.make_active(
            armature
        )

        bpy.context.view_layer.update()

        print()
        print(
            "========================================"
        )
        print(
            "MIXAMO CHARACTER IMPORTED"
        )
        print(
            "========================================"
        )
        print(
            "Source:",
            filepath
        )
        print(
            "Original armature:",
            old_name
        )
        print(
            "Armature:",
            armature.name
        )
        print(
            "Rig:",
            rig.get_rig_display_name(
                armature
            )
        )
        print(
            "Embedded animation: ignored"
        )
        print(
            "========================================"
        )

        return armature

    except Exception:
        #
        # Remove anything that survived a failed import.
        #
        failed_objects = [
            obj
            for obj in bpy.data.objects
            if obj not in objects_before
        ]

        remove_imported_objects(
            failed_objects
        )

        remove_new_unused_actions(
            actions_before
        )

        raise


def setup_mixamo_character(filepath):
    if not bpy.data.filepath:
        raise RuntimeError(
            "Save the Blender file before importing the character.\n\n"
            "The .blend filename is used to locate "
            "SourceModels/<Character>.glb."
        )

    print()
    print(
        "========================================"
    )
    print(
        "IMPORT & SETUP MIXAMO CHARACTER"
    )
    print(
        "========================================"
    )

    armature = (
        import_mixamo_character(
            filepath
        )
    )

    print()
    print(
        "Preparing imported character..."
    )

    target_mesh = (
        prepare.prepare_mixamo_character()
    )

    print()
    print(
        "========================================"
    )
    print(
        "CHARACTER SETUP COMPLETE"
    )
    print(
        "========================================"
    )
    print(
        "Armature:",
        armature.name
    )
    print(
        "Mesh:",
        target_mesh.name
    )
    print(
        "Pose Position:",
        armature.data.pose_position
    )
    print(
        "========================================"
    )

    return (
        armature,
        target_mesh
    )


class JOHAN_OT_import_mixamo_character(
    bpy.types.Operator
):
    bl_idname = (
        "johan.import_mixamo_character"
    )

    bl_label = (
        "Import Mixamo Character Only"
    )

    bl_description = (
        "Advanced: import the Mixamo FBX without "
        "material restoration or grounding"
    )

    filepath: bpy.props.StringProperty(
        subtype='FILE_PATH'
    )

    filter_glob: bpy.props.StringProperty(
        default=defaults.CHARACTER_FILE_FILTER,
        options={'HIDDEN'}
    )

    def invoke(
        self,
        context,
        event
    ):
        context.window_manager.fileselect_add(
            self
        )

        return {
            'RUNNING_MODAL'
        }

    def execute(
        self,
        context
    ):
        try:
            armature = (
                import_mixamo_character(
                    self.filepath
                )
            )

        except Exception as e:
            print()
            print(
                "========================================"
            )
            print(
                "MIXAMO CHARACTER IMPORT FAILED"
            )
            print(
                "========================================"
            )
            print(
                str(e)
            )

            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            f"Imported Mixamo character "
            f"as '{armature.name}'."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_setup_mixamo_character(
    bpy.types.Operator
):
    bl_idname = (
        "johan.setup_mixamo_character"
    )

    bl_label = (
        "Import & Setup Mixamo Character"
    )

    bl_description = (
        "Import a Mixamo character, rename it to RiggedMesh, "
        "restore materials, neutralize animation state and ground it"
    )

    filepath: bpy.props.StringProperty(
        subtype='FILE_PATH'
    )

    filter_glob: bpy.props.StringProperty(
        default=defaults.CHARACTER_FILE_FILTER,
        options={'HIDDEN'}
    )

    def invoke(
        self,
        context,
        event
    ):
        context.window_manager.fileselect_add(
            self
        )

        return {
            'RUNNING_MODAL'
        }

    def execute(
        self,
        context
    ):
        try:
            (
                armature,
                target_mesh
            ) = setup_mixamo_character(
                self.filepath
            )

        except Exception as e:
            print()
            print(
                "========================================"
            )
            print(
                "IMPORT & SETUP MIXAMO CHARACTER FAILED"
            )
            print(
                "========================================"
            )
            print(
                str(e)
            )

            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            f"Imported and prepared "
            f"'{armature.name}'."
        )

        return {
            'FINISHED'
        }


classes = (
    JOHAN_OT_import_mixamo_character,
    JOHAN_OT_setup_mixamo_character,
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
