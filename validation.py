import bpy
import os

from . import equipment
from . import paths
from . import rig


def validate_character():
    results = []

    if not bpy.data.filepath:
        results.append((False, "Master .blend saved"))
        return results

    results.append((True, "Master .blend saved"))

    target = bpy.data.objects.get(rig.ARMATURE_NAME)

    if not target:
        results.append((False, "RiggedMesh found"))
        return results

    results.append((True, "RiggedMesh found"))

    rig_type = rig.get_rig_type(target)

    results.append((
        rig_type != rig.RIG_UNKNOWN,
        f"Supported skeleton: {rig.get_rig_display_name(target)}"
    ))

    if rig_type == rig.RIG_MIXAMO:
        finger_bones = [
            "mixamorig:LeftHandIndex1",
            "mixamorig:RightHandIndex1",
            "mixamorig:LeftHandThumb1",
            "mixamorig:RightHandThumb1",
        ]

        fingers_ok = all(
            target.data.bones.get(name)
            for name in finger_bones
        )

        results.append((
            fingers_ok,
            "Mixamo finger bones present"
        ))

    if rig_type in {rig.RIG_MIXAMO, rig.RIG_MESHY}:
        prepared = bool(target.get("johan_character_prepared", False))
        results.append((
            prepared,
            f"{rig.get_rig_display_name(target)} character prepared"
        ))

    source_model = paths.get_source_model_path()

    if rig_type == rig.RIG_MESHY:
        results.append((True, "Meshy materials retained from current file"))
    else:
        results.append((
            bool(source_model and os.path.isfile(source_model)),
            "Source model found"
        ))

    active_folder = paths.get_active_animations_folder()
    active_count = 0

    if active_folder and os.path.isdir(active_folder):
        active_count = len([
            name for name in os.listdir(active_folder)
            if name.lower().endswith(".fbx")
        ])

    if rig_type == rig.RIG_MESHY:
        embedded_count = len([
            action
            for action in bpy.data.actions
            if not action.get("johan_generated_animation", False)
        ])
        results.append((
            embedded_count > 0,
            f"Embedded Actions: {embedded_count}"
        ))
    else:
        results.append((
            active_count > 0,
            f"Active animations: {active_count}"
        ))

    right_root = bpy.data.objects.get(
        equipment.RIGHT_ROOT_NAME
    )

    if right_root:
        attached = (
            right_root.parent == target
            and right_root.parent_type == 'BONE'
            and bool(right_root.parent_bone)
        )

        results.append((
            attached,
            "RIGHT_ROOT attached"
        ))

    left_root = bpy.data.objects.get(
        equipment.LEFT_ROOT_NAME
    )

    if left_root:
        attached = (
            left_root.parent == target
            and left_root.parent_type == 'BONE'
            and bool(left_root.parent_bone)
        )

        results.append((
            attached,
            "LEFT_ROOT attached"
        ))

    output_folder = paths.get_output_folder()

    results.append((
        bool(output_folder),
        "Output path available"
    ))

    return results


def has_errors():
    return any(
        not ok
        for ok, text in validate_character()
    )


def register():
    pass


def unregister():
    pass
