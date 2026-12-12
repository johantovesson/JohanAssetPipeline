import bpy

from mathutils import Quaternion

from . import rig


PROP_PREFIX = "johan_wrist_correction::"


def get_target():
    return rig.get_target()


def get_active_action(target):
    if not target.animation_data or not target.animation_data.action:
        raise RuntimeError("RiggedMesh has no active Action.")

    return target.animation_data.action


def get_prop_name(action_name, bone_name):
    return f"{PROP_PREFIX}{action_name}::{bone_name}"


def get_correction(target, action_name, bone_name):
    prop_name = get_prop_name(action_name, bone_name)

    if prop_name not in target:
        return None

    values = target[prop_name]

    if len(values) != 4:
        return None

    q = Quaternion((
        values[0],
        values[1],
        values[2],
        values[3],
    ))

    q.normalize()

    return q


def has_correction(target, action_name, bone_name):
    return get_correction(target, action_name, bone_name) is not None


def clear_correction(target, action_name, bone_name, action=None):
    prop_name = get_prop_name(action_name, bone_name)

    if prop_name not in target:
        return False

    correction = get_correction(target, action_name, bone_name)

    if action is not None and correction is not None:
        inverse = correction.inverted()
        inverse.normalize()
        apply_correction_to_action(target, action, bone_name, inverse)

    del target[prop_name]
    return True


def get_action_correction_bone_names(target, action_name):
    prefix = f"{PROP_PREFIX}{action_name}::"
    return sorted(
        (
            prop_name[len(prefix):]
            for prop_name in target.keys()
            if prop_name.startswith(prefix)
        ),
        key=str.lower
    )


def clear_action_corrections(target, action_name, action=None):
    bone_names = get_action_correction_bone_names(target, action_name)

    for bone_name in bone_names:
        clear_correction(target, action_name, bone_name, action)

    return len(bone_names)


def record_corrections(bone_names):
    target = get_target()
    action = get_active_action(target)

    if bpy.context.mode != 'POSE':
        raise RuntimeError("Enter Pose Mode before recording bone corrections.")

    if bpy.context.view_layer.objects.active != target:
        raise RuntimeError("Make RiggedMesh the active armature before recording corrections.")

    bone_names = list(dict.fromkeys(bone_names))

    if not bone_names:
        raise RuntimeError("Select at least one corrected pose bone.")

    pose_bones = []

    for bone_name in bone_names:
        pb = target.pose.bones.get(bone_name)

        if not pb:
            raise RuntimeError(f"Could not find pose bone '{bone_name}'.")

        pose_bones.append(pb)

    scene = bpy.context.scene
    frame = scene.frame_current
    corrected_bases = {
        pb.name: pb.matrix_basis.copy()
        for pb in pose_bones
    }

    frame_start = int(round(action.frame_range[0]))
    frame_end = int(round(action.frame_range[1]))

    for pb in pose_bones:
        pb.matrix_basis.identity()

    bpy.context.view_layer.update()

    if frame < frame_end:
        scene.frame_set(frame + 1)
    elif frame > frame_start:
        scene.frame_set(frame - 1)

    scene.frame_set(frame)
    bpy.context.view_layer.update()

    corrections = []

    for pb in pose_bones:
        base_basis = pb.matrix_basis.copy()
        delta = base_basis.inverted() @ corrected_bases[pb.name]
        correction = delta.to_quaternion()
        correction.normalize()

        if abs(correction.angle) <= 0.0001:
            continue

        previous = get_correction(target, action.name, pb.name)
        stored = correction if previous is None else previous @ correction
        stored.normalize()

        target[get_prop_name(action.name, pb.name)] = [
            stored.w,
            stored.x,
            stored.y,
            stored.z,
        ]

        corrections.append((pb.name, correction, stored))

    if not corrections:
        for pb in pose_bones:
            pb.matrix_basis = corrected_bases[pb.name]

        bpy.context.view_layer.update()
        raise RuntimeError(
            "The selected bones have no measurable correction. Rotate the "
            "selected pose bones without inserting keyframes, then record again."
        )

    for bone_name, correction, stored in corrections:
        print(
            f"Johan bone correction {action.name} / {bone_name}: "
            f"({stored.w:.6f}, {stored.x:.6f}, "
            f"{stored.y:.6f}, {stored.z:.6f})"
        )

        apply_correction_to_action(target, action, bone_name, correction)

    scene.frame_set(frame)
    bpy.context.view_layer.update()

    return action.name, len(corrections)


def record_correction(bone_name):
    action_name, count = record_corrections((bone_name,))
    return action_name


def apply_correction_to_action(target, action, bone_name, correction):
    if not target.animation_data:
        target.animation_data_create()

    target.animation_data.action = action

    pb = target.pose.bones.get(bone_name)

    if not pb:
        raise RuntimeError(f"Could not find pose bone '{bone_name}'.")

    scene = bpy.context.scene
    old_frame = scene.frame_current

    frame_start = int(round(action.frame_range[0]))
    frame_end = int(round(action.frame_range[1]))

    correction_matrix = correction.to_matrix().to_4x4()
    base_bases = []

    for frame in range(frame_start, frame_end + 1):
        scene.frame_set(frame)
        bpy.context.view_layer.update()

        base_bases.append(pb.matrix_basis.copy())

    previous_quaternion = None
    previous_euler = None

    for frame_offset, frame in enumerate(range(frame_start, frame_end + 1)):
        scene.frame_set(frame)
        bpy.context.view_layer.update()

        pb.matrix_basis = base_bases[frame_offset] @ correction_matrix

        bpy.context.view_layer.update()

        if pb.rotation_mode == 'QUATERNION':
            current_quaternion = pb.rotation_quaternion.copy()

            if previous_quaternion is not None and previous_quaternion.dot(current_quaternion) < 0.0:
                current_quaternion.negate()

            pb.rotation_quaternion = current_quaternion
            previous_quaternion = current_quaternion.copy()

            pb.keyframe_insert(
                data_path="rotation_quaternion",
                frame=frame,
                group=bone_name
            )

        elif pb.rotation_mode == 'AXIS_ANGLE':
            pb.keyframe_insert(
                data_path="rotation_axis_angle",
                frame=frame,
                group=bone_name
            )

        else:
            current_euler = pb.rotation_euler.copy()

            if previous_euler is not None:
                current_euler.make_compatible(previous_euler)

            pb.rotation_euler = current_euler
            previous_euler = current_euler.copy()

            pb.keyframe_insert(
                data_path="rotation_euler",
                frame=frame,
                group=bone_name
            )

    scene.frame_set(old_frame)
    bpy.context.view_layer.update()


def apply_action_corrections(target, action):
    count = 0

    bone_names = get_action_correction_bone_names(target, action.name)

    for bone_name in bone_names:
        correction = get_correction(target, action.name, bone_name)

        if correction is None:
            continue

        apply_correction_to_action(
            target,
            action,
            bone_name,
            correction
        )

        count += 1

    return count


class JOHAN_OT_record_right_wrist_correction(bpy.types.Operator):
    bl_idname = "johan.record_right_wrist_correction"
    bl_label = "Record Right Wrist Correction"

    def execute(self, context):
        try:
            target = get_target()
            action_name = record_correction(rig.get_right_hand_name(target))

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report({'INFO'}, f"Recorded right wrist correction for '{action_name}'.")
        return {'FINISHED'}


class JOHAN_OT_record_left_wrist_correction(bpy.types.Operator):
    bl_idname = "johan.record_left_wrist_correction"
    bl_label = "Record Left Wrist Correction"

    def execute(self, context):
        try:
            target = get_target()
            action_name = record_correction(rig.get_left_hand_name(target))

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report({'INFO'}, f"Recorded left wrist correction for '{action_name}'.")
        return {'FINISHED'}


class JOHAN_OT_clear_right_wrist_correction(bpy.types.Operator):
    bl_idname = "johan.clear_right_wrist_correction"
    bl_label = "Clear Right Wrist Correction"

    def execute(self, context):
        try:
            target = get_target()
            action = get_active_action(target)
            bone_name = rig.get_right_hand_name(target)

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        clear_correction(target, action.name, bone_name, action)

        self.report({'INFO'}, f"Cleared right wrist correction for '{action.name}'.")
        return {'FINISHED'}


class JOHAN_OT_clear_left_wrist_correction(bpy.types.Operator):
    bl_idname = "johan.clear_left_wrist_correction"
    bl_label = "Clear Left Wrist Correction"

    def execute(self, context):
        try:
            target = get_target()
            action = get_active_action(target)
            bone_name = rig.get_left_hand_name(target)

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        clear_correction(target, action.name, bone_name, action)

        self.report({'INFO'}, f"Cleared left wrist correction for '{action.name}'.")
        return {'FINISHED'}


class JOHAN_OT_record_selected_bone_corrections(bpy.types.Operator):
    bl_idname = "johan.record_selected_bone_corrections"
    bl_label = "Record Selected Bone Corrections"
    bl_description = (
        "Bake the current rotation adjustments of all selected pose bones "
        "across this animation and retain them for future rebuilds"
    )

    def execute(self, context):
        try:
            selected = context.selected_pose_bones or []
            action_name, count = record_corrections(pb.name for pb in selected)
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report({'INFO'}, f"Recorded {count} bone correction(s) for '{action_name}'.")
        return {'FINISHED'}


class JOHAN_OT_clear_action_bone_corrections(bpy.types.Operator):
    bl_idname = "johan.clear_action_bone_corrections"
    bl_label = "Clear Animation Bone Corrections"
    bl_description = "Remove all stored bone corrections for the active animation"

    def execute(self, context):
        try:
            target = get_target()
            action = get_active_action(target)
            count = clear_action_corrections(target, action.name, action)
        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report({'INFO'}, f"Cleared {count} bone correction(s) for '{action.name}'.")
        return {'FINISHED'}


classes = (
    JOHAN_OT_record_right_wrist_correction,
    JOHAN_OT_record_left_wrist_correction,
    JOHAN_OT_clear_right_wrist_correction,
    JOHAN_OT_clear_left_wrist_correction,
    JOHAN_OT_record_selected_bone_corrections,
    JOHAN_OT_clear_action_bone_corrections,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
