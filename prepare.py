import bpy

from . import grounding
from . import materials
from . import rig


def preserve_embedded_actions(target):
    actions = []

    if target.animation_data and target.animation_data.action:
        actions.append(target.animation_data.action)

    if target.animation_data:
        for track in target.animation_data.nla_tracks:
            for strip in track.strips:
                if strip.action:
                    actions.append(strip.action)

    prefix = 'pose.bones["'

    for action in bpy.data.actions:
        if action.get("johan_generated_animation", False):
            continue

        compatible = False

        for layer in action.layers:
            for strip in layer.strips:
                if not hasattr(strip, "channelbags"):
                    continue

                for channelbag in strip.channelbags:
                    for fcurve in channelbag.fcurves:
                        path = fcurve.data_path

                        if not path.startswith(prefix):
                            continue

                        bone_name = path[len(prefix):].split('"]', 1)[0]

                        if target.data.bones.get(bone_name):
                            compatible = True
                            break

                    if compatible:
                        break

                if compatible:
                    break

            if compatible:
                break

        if compatible:
            actions.append(action)

    unique = []

    for action in actions:
        if action in unique:
            continue

        action.use_fake_user = True
        unique.append(action)

    return len(unique)


def clear_character_animation_state(target):
    if not target.animation_data:
        return

    if target.animation_data.action:
        print(
            "Clearing active imported Action:",
            target.animation_data.action.name
        )

        target.animation_data.action = (
            None
        )

    #
    # NLA can drive a character even when Action is None.
    #
    for track in target.animation_data.nla_tracks:
        track.mute = (
            True
        )

    bpy.context.view_layer.update()


def clear_character_pose(target):
    rig.make_active(
        target
    )

    target.data.pose_position = (
        'POSE'
    )

    #
    # The FBX importer can leave PoseBone basis transforms at the
    # last evaluated imported animation pose even after its Action
    # is disconnected.
    #
    # Our master character must start with a neutral pose.
    #
    for pose_bone in target.pose.bones:
        pose_bone.location = (
            0.0,
            0.0,
            0.0
        )

        pose_bone.rotation_euler = (
            0.0,
            0.0,
            0.0
        )

        pose_bone.rotation_quaternion = (
            1.0,
            0.0,
            0.0,
            0.0
        )

        pose_bone.rotation_axis_angle = (
            0.0,
            0.0,
            1.0,
            0.0
        )

        pose_bone.scale = (
            1.0,
            1.0,
            1.0
        )

        pose_bone.matrix_basis.identity()

    bpy.context.view_layer.update()


def prepare_mixamo_character():
    target = (
        rig.get_target()
    )

    if (
        rig.get_rig_type(
            target
        )
        != rig.RIG_MIXAMO
    ):
        raise RuntimeError(
            "Prepare Mixamo Character requires "
            "a Mixamo skeleton."
        )

    print()
    print(
        "========================================"
    )

    print(
        "PREPARE MIXAMO CHARACTER"
    )

    print(
        "========================================"
    )

    #
    # 1. Strip the character master of imported animation state.
    #
    clear_character_animation_state(
        target
    )

    #
    # 2. Reset Pose Position to the actual neutral/rest transform.
    #
    clear_character_pose(
        target
    )

    #
    # 3. Restore texture/material from:
    #
    # SourceModels/<Character>.glb
    #
    target_mesh = (
        materials.restore_source_materials()
    )

    #
    # 4. Ground the neutral character.
    #
    before_z, after_z = (
        grounding.ground_character()
    )

    #
    # 5. Leave the master in Pose Position.
    #
    # Rest and Pose should now occupy the same world-space height
    # until a canonical animation Action is selected.
    #
    target.data.pose_position = (
        'POSE'
    )

    if target.animation_data:
        target.animation_data.action = (
            None
        )

    bpy.context.view_layer.update()

    target[
        "johan_character_prepared"
    ] = True

    print()
    print(
        "Mixamo character preparation complete."
    )

    print(
        "Mesh:",
        target_mesh.name
    )

    print(
        f"Ground: "
        f"{before_z:.6f} -> "
        f"{after_z:.6f}"
    )

    print(
        "Active Action: None"
    )

    print(
        "Pose Position: POSE"
    )

    print(
        "========================================"
    )

    return target_mesh


def prepare_meshy_character():
    target = rig.get_target()

    if rig.get_rig_type(target) != rig.RIG_MESHY:
        raise RuntimeError(
            "Prepare Meshy Character requires a Meshy skeleton."
        )

    print()
    print("========================================")
    print("PREPARE MESHY CHARACTER")
    print("========================================")

    preserved = preserve_embedded_actions(target)
    clear_character_animation_state(target)
    clear_character_pose(target)

    # Meshy imports already contain their authored materials and textures.
    # Do not replace them with a SourceModels donor mesh.
    target_mesh = materials.get_target_mesh(target)
    before_z, after_z = grounding.ground_character()

    target.data.pose_position = 'POSE'

    if target.animation_data:
        target.animation_data.action = None

    bpy.context.view_layer.update()

    target["johan_character_prepared"] = True

    print()
    print("Meshy character preparation complete.")
    print("Mesh:", target_mesh.name)
    print(f"Preserved embedded Actions: {preserved}")
    print(f"Ground: {before_z:.6f} -> {after_z:.6f}")
    print("Active Action: None")
    print("Pose Position: POSE")

    return target_mesh


def prepare_character():
    target = rig.get_target()
    rig_type = rig.get_rig_type(target)

    if rig_type == rig.RIG_MIXAMO:
        return prepare_mixamo_character()

    if rig_type == rig.RIG_MESHY:
        return prepare_meshy_character()

    raise RuntimeError(
        "Prepare Character supports Mixamo and Meshy skeletons."
    )


class JOHAN_OT_prepare_mixamo_character(
    bpy.types.Operator
):
    bl_idname = (
        "johan.prepare_mixamo_character"
    )

    bl_label = (
        "Prepare Mixamo Character"
    )

    bl_description = (
        "Clear imported animation state, reset the neutral pose, "
        "restore materials and ground the Mixamo character"
    )

    def execute(
        self,
        context
    ):
        try:
            target_mesh = (
                prepare_mixamo_character()
            )

        except Exception as e:
            print()
            print(
                "========================================"
            )

            print(
                "PREPARE MIXAMO CHARACTER FAILED"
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
            f"Prepared Mixamo character "
            f"'{target_mesh.name}'."
        )

        return {
            'FINISHED'
        }


classes = (
    JOHAN_OT_prepare_mixamo_character,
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
