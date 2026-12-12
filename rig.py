import bpy


ARMATURE_NAME = "RiggedMesh"

RIG_UNKNOWN = "UNKNOWN"
RIG_SORCERESS = "SORCERESS"
RIG_MIXAMO = "MIXAMO"
RIG_MESHY = "MESHY"


def get_target():
    target = bpy.data.objects.get(ARMATURE_NAME)

    if not target:
        raise RuntimeError(f"Could not find character armature '{ARMATURE_NAME}'.")

    if target.type != 'ARMATURE':
        raise RuntimeError(f"'{ARMATURE_NAME}' is not an armature.")

    return target


def get_rig_type(target=None):
    if target is None:
        target = get_target()

    bones = target.data.bones

    if bones.get("mixamorig:Hips") and bones.get("mixamorig:RightHand") and bones.get("mixamorig:LeftHand"):
        return RIG_MIXAMO

    if (
        bones.get("Hips")
        and bones.get("RightHand")
        and bones.get("LeftHand")
        and bones.get("RightFoot")
        and bones.get("LeftFoot")
    ):
        return RIG_MESHY

    if bones.get("pelvis") and bones.get("spine_01") and bones.get("hand_r") and bones.get("hand_l"):
        return RIG_SORCERESS

    return RIG_UNKNOWN


def get_right_hand_name(target=None):
    rig_type = get_rig_type(target)

    if rig_type == RIG_MIXAMO:
        return "mixamorig:RightHand"

    if rig_type == RIG_MESHY:
        return "RightHand"

    if rig_type == RIG_SORCERESS:
        return "hand_r"

    raise RuntimeError("Could not determine right-hand bone for character rig.")


def get_left_hand_name(target=None):
    rig_type = get_rig_type(target)

    if rig_type == RIG_MIXAMO:
        return "mixamorig:LeftHand"

    if rig_type == RIG_MESHY:
        return "LeftHand"

    if rig_type == RIG_SORCERESS:
        return "hand_l"

    raise RuntimeError("Could not determine left-hand bone for character rig.")


def get_rig_display_name(target=None):
    rig_type = get_rig_type(target)

    if rig_type == RIG_MIXAMO:
        return "Mixamo"

    if rig_type == RIG_MESHY:
        return "Meshy"

    if rig_type == RIG_SORCERESS:
        return "Sorceress"

    return "Unknown"


def get_hips_name(target=None):
    rig_type = get_rig_type(target)

    if rig_type == RIG_MIXAMO:
        return "mixamorig:Hips"

    if rig_type == RIG_MESHY:
        return "Hips"

    if rig_type == RIG_SORCERESS:
        return "pelvis"

    raise RuntimeError("Could not determine hips bone for character rig.")


def get_foot_names(target=None):
    rig_type = get_rig_type(target)

    if rig_type == RIG_MIXAMO:
        return (
            "mixamorig:LeftFoot",
            "mixamorig:RightFoot",
        )

    if rig_type == RIG_MESHY:
        return (
            "LeftFoot",
            "RightFoot",
        )

    if rig_type == RIG_SORCERESS:
        return (
            "foot_l",
            "foot_r",
        )

    raise RuntimeError("Could not determine foot bones for character rig.")


def get_toe_names(target=None):
    rig_type = get_rig_type(target)

    if rig_type == RIG_MIXAMO:
        return (
            "mixamorig:LeftToeBase",
            "mixamorig:RightToeBase",
        )

    if rig_type == RIG_MESHY:
        return (
            "LeftToeBase",
            "RightToeBase",
        )

    if rig_type == RIG_SORCERESS:
        return (
            "toe_l",
            "toe_r",
        )

    raise RuntimeError("Could not determine toe bones for character rig.")


def uses_direct_humanoid_actions(target=None):
    return get_rig_type(target) in {
        RIG_MIXAMO,
        RIG_MESHY,
    }


def make_active(obj):
    if not obj:
        raise RuntimeError("Cannot activate a null object.")

    if obj.name not in bpy.context.view_layer.objects:
        raise RuntimeError(f"Object '{obj.name}' is not in the active View Layer.")

    obj.hide_set(False)
    obj.hide_viewport = False

    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    if obj.mode != 'OBJECT':
        try:
            bpy.ops.object.mode_set(mode='OBJECT')
        except RuntimeError:
            pass

    bpy.ops.object.select_all(action='DESELECT')

    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    
    
def register():
    pass


def unregister():
    pass
