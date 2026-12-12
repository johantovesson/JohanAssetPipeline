import bpy
import hashlib
import json
import os
import sys
import math

from mathutils import Matrix, Vector

from . import animation_sets
from . import corrections
from . import grounding
from . import paths
from . import retarget
from . import rig


GENERATED_PROP = "johan_generated_animation"
TEMP_PREFIX = "__JOHAN_TEMP__"
ANIMATION_BUILD_VERSION = 17


REQUIRED_HUMANOID_BONES = frozenset((
    "Hips",
    "Spine",
    "Spine1",
    "Spine2",
    "Neck",
    "Head",
    "LeftShoulder",
    "LeftArm",
    "LeftForeArm",
    "LeftHand",
    "RightShoulder",
    "RightArm",
    "RightForeArm",
    "RightHand",
    "LeftUpLeg",
    "LeftLeg",
    "LeftFoot",
    "LeftToeBase",
    "RightUpLeg",
    "RightLeg",
    "RightFoot",
    "RightToeBase",
))


def iter_action_fcurves(action):
    seen = set()

    if not hasattr(action, "layers"):
        return

    for layer in action.layers:
        for strip in layer.strips:
            if not hasattr(strip, "channelbags"):
                continue

            for channelbag in strip.channelbags:
                for fcurve in channelbag.fcurves:
                    pointer = fcurve.as_pointer()

                    if pointer in seen:
                        continue

                    seen.add(pointer)
                    yield fcurve


def normalize_humanoid_bone_name(name):
    if name.startswith("mixamorig:"):
        return name[len("mixamorig:"):]

    return name


def is_required_humanoid_bone(name):
    return normalize_humanoid_bone_name(name) in REQUIRED_HUMANOID_BONES


def remove_action_paths(action, data_paths):
    if not data_paths:
        return 0

    removed = 0

    for layer in action.layers:
        for strip in layer.strips:
            if not hasattr(strip, "channelbags"):
                continue

            for channelbag in strip.channelbags:
                for fcurve in list(channelbag.fcurves):
                    if fcurve.data_path not in data_paths:
                        continue

                    channelbag.fcurves.remove(fcurve)
                    removed += 1

    return removed


def normalize_action_ground_height(target, action):
    """Remove a constant imported hip-height offset from one generated Action."""
    hip = target.pose.bones.get(
        rig.get_hips_name(target)
    )

    if not hip:
        raise RuntimeError(
            f"Cannot ground '{action.name}': no hips/pelvis pose bone was found."
        )

    meshes = grounding.get_skinned_meshes(target)
    scene = bpy.context.scene
    old_pose_position = target.data.pose_position
    old_frame = scene.frame_current

    try:
        target.data.pose_position = 'REST'

        if target.animation_data:
            target.animation_data.action = None

        bpy.context.view_layer.update()
        rest_ground_z = grounding.get_lowest_world_z(meshes)

        target.data.pose_position = 'POSE'
        assign_action_to_target(target, action)
        start_frame = int(round(action.frame_range[0]))
        scene.frame_set(start_frame)
        bpy.context.view_layer.update()
        pose_ground_z = grounding.get_lowest_world_z(meshes)
        world_delta_z = rest_ground_z - pose_ground_z

        # Convert a world-Z correction into this pose bone's location-channel
        # coordinates. Mixamo hips commonly use local Y for world height, but
        # deriving the basis also supports differently oriented target rigs.
        original_location = hip.location.copy()
        original_head = target.matrix_world @ hip.head
        columns = []

        for axis in range(3):
            hip.location = original_location.copy()
            hip.location[axis] += 1.0
            bpy.context.view_layer.update()
            columns.append((target.matrix_world @ hip.head) - original_head)

        hip.location = original_location
        bpy.context.view_layer.update()

        from mathutils import Matrix, Vector
        basis = Matrix((columns[0], columns[1], columns[2])).transposed()

        if abs(basis.determinant()) < 1.0e-12:
            raise RuntimeError(
                f"Cannot ground '{action.name}': hips location basis is singular."
            )

        local_delta = basis.inverted() @ Vector((0.0, 0.0, world_delta_z))
        data_path = hip.path_from_id("location")
        curves = {
            fcurve.array_index: fcurve
            for fcurve in iter_action_fcurves(action)
            if fcurve.data_path == data_path
        }

        for axis, delta in enumerate(local_delta):
            if abs(delta) <= 1.0e-9:
                continue

            fcurve = curves.get(axis)

            if not fcurve:
                raise RuntimeError(
                    f"Cannot ground '{action.name}': missing hips location "
                    f"curve for axis {axis}."
                )

            for key in fcurve.keyframe_points:
                key.co.y += delta
                key.handle_left.y += delta
                key.handle_right.y += delta

            fcurve.update()

        # Some Meshy Actions carry constant armature-object rotation/scale
        # channels.  Aligning the hips to that Action's rest pose preserves
        # the authored animation, but the transformed rest pose can still be
        # above or below world Z=0.  Apply the remaining constant correction
        # to the Action's object-location Z channel.
        object_delta_z = -rest_ground_z

        if abs(object_delta_z) > 1.0e-5:
            object_z_curve = next((
                fcurve
                for fcurve in iter_action_fcurves(action)
                if fcurve.data_path == "location" and fcurve.array_index == 2
            ), None)

            if target.parent or not object_z_curve:
                raise RuntimeError(
                    f"Cannot ground '{action.name}': transformed armature "
                    "rest pose needs an object-location Z curve."
                )

            for key in object_z_curve.keyframe_points:
                key.co.y += object_delta_z
                key.handle_left.y += object_delta_z
                key.handle_right.y += object_delta_z

            object_z_curve.update()

        scene.frame_set(start_frame)
        bpy.context.view_layer.update()
        final_ground_z = grounding.get_lowest_world_z(meshes)

        print(
            f"  Ground correction: {world_delta_z:+.5f} world Z "
            f"({pose_ground_z:.5f} -> {final_ground_z:.5f})"
        )

        action["johan_ground_correction_z"] = float(world_delta_z)
        action["johan_object_ground_correction_z"] = float(object_delta_z)

    finally:
        target.data.pose_position = old_pose_position
        assign_action_to_target(target, action)
        scene.frame_set(old_frame)
        bpy.context.view_layer.update()


def get_baking_module():
    for name, module in sys.modules.items():
        if (
            name.endswith(".baking")
            and hasattr(
                module,
                "transfer_anim"
            )
        ):
            return module

    raise RuntimeError(
        "Could not find Blender Animation "
        "Retargeting baking module."
    )


def remove_action(action):
    if not action:
        return

    for obj in bpy.data.objects:
        if not obj.animation_data:
            continue

        if obj.animation_data.action == action:
            obj.animation_data.action = None

    if action.name in bpy.data.actions:
        bpy.data.actions.remove(
            action
        )


def cleanup_temp_actions():
    for action in list(
        bpy.data.actions
    ):
        if TEMP_PREFIX in action.name:
            remove_action(
                action
            )


def action_keyframe_count(action):
    if not action:
        return 0

    count = 0
    seen = set()

    if hasattr(
        action,
        "layers"
    ):
        for layer in action.layers:
            for strip in layer.strips:
                if not hasattr(
                    strip,
                    "channelbags"
                ):
                    continue

                for channelbag in strip.channelbags:
                    for fcurve in channelbag.fcurves:
                        pointer = (
                            fcurve.as_pointer()
                        )

                        if pointer in seen:
                            continue

                        seen.add(
                            pointer
                        )

                        count += len(
                            fcurve.keyframe_points
                        )

    return count


def action_has_keys(action):
    return (
        action_keyframe_count(
            action
        )
        > 0
    )


def get_file_source_signature(filepath):
    absolute_path = os.path.normcase(
        os.path.normpath(
            os.path.abspath(
                filepath
            )
        )
    )

    try:
        stat = os.stat(
            filepath
        )

        mtime_ns = str(
            stat.st_mtime_ns
        )

        size = str(
            stat.st_size
        )

    except OSError:
        mtime_ns = "0"
        size = "0"

    return (
        absolute_path,
        mtime_ns,
        size
    )


def get_action_source_signature(action):
    digest = hashlib.sha256()
    digest.update(action.name.encode("utf-8"))

    curves = sorted(
        iter_action_fcurves(action),
        key=lambda curve: (curve.data_path, curve.array_index)
    )

    for curve in curves:
        digest.update(curve.data_path.encode("utf-8"))
        digest.update(str(curve.array_index).encode("ascii"))

        for key in curve.keyframe_points:
            digest.update(
                f"{key.co.x:.9g},{key.co.y:.9g};".encode("ascii")
            )

    return digest.hexdigest()


def get_source_signature(source_kind, source):
    if source_kind == 'ACTION':
        return get_action_source_signature(source)

    return "|".join(get_file_source_signature(source))


def action_is_current(
    action,
    game_action_name,
    source_kind,
    source,
    mirror=False,
    reverse=False,
    rotation_degrees=0.0
):
    if not action:
        return False

    if not action.get(
        GENERATED_PROP,
        False
    ):
        return False

    if not action_has_keys(
        action
    ):
        return False

    if (
        action.get(
            "johan_game_action",
            ""
        )
        != game_action_name
    ):
        return False

    if int(action.get("johan_builder_version", 0)) != ANIMATION_BUILD_VERSION:
        return False

    if bool(action.get("johan_mirrored", False)) != bool(mirror):
        return False

    if bool(action.get("johan_reversed", False)) != bool(reverse):
        return False

    if abs(float(action.get("johan_rotation_degrees", 0.0)) - float(rotation_degrees)) > 0.0001:
        return False

    expected_signature = get_source_signature(source_kind, source)
    stored_kind = action.get("johan_source_kind", 'FILE')
    stored_signature = action.get("johan_source_signature", "")

    if stored_signature:
        return stored_kind == source_kind and stored_signature == expected_signature

    if source_kind != 'FILE':
        return False

    expected_path, expected_mtime, expected_size = get_file_source_signature(source)

    stored_path = os.path.normcase(
        os.path.normpath(
            action.get(
                "johan_source_path",
                ""
            )
        )
    )

    stored_mtime = str(
        action.get(
            "johan_source_mtime_ns",
            "0"
        )
    )

    stored_size = str(
        action.get(
            "johan_source_size",
            "0"
        )
    )

    return (
        stored_path == expected_path
        and stored_mtime == expected_mtime
        and stored_size == expected_size
    )


def store_source_metadata(
    action,
    game_action_name,
    source_kind,
    source
):
    action[
        GENERATED_PROP
    ] = True

    action[
        "johan_game_action"
    ] = game_action_name

    action["johan_source_kind"] = source_kind
    action["johan_source_signature"] = get_source_signature(source_kind, source)

    if source_kind == 'ACTION':
        action["johan_source_action"] = source.name
        action["johan_source_path"] = ""
        action["johan_source_file"] = ""
        action["johan_source_mtime_ns"] = "0"
        action["johan_source_size"] = "0"
    else:
        absolute_path, mtime_ns, size = get_file_source_signature(source)
        action["johan_source_path"] = absolute_path
        action["johan_source_file"] = os.path.basename(source)
        action["johan_source_mtime_ns"] = mtime_ns
        action["johan_source_size"] = size

    action["johan_builder_version"] = ANIMATION_BUILD_VERSION


def store_transform_metadata(action, mirror=False, reverse=False, rotation_degrees=0.0):
    action["johan_mirrored"] = bool(mirror)
    action["johan_reversed"] = bool(reverse)
    action["johan_rotation_degrees"] = float(rotation_degrees)


def reverse_action(action):
    start, end = (float(value) for value in action.frame_range)
    frame_sum = start + end

    for fcurve in iter_action_fcurves(action):
        for key in fcurve.keyframe_points:
            old_left = key.handle_left.copy()
            old_right = key.handle_right.copy()
            key.co.x = frame_sum - key.co.x
            key.handle_left = (
                frame_sum - old_right.x,
                old_right.y,
            )
            key.handle_right = (
                frame_sum - old_left.x,
                old_left.y,
            )

        fcurve.update()


def flipped_bone_name(name, available_names):
    pairs = (
        ("Left", "Right"),
        ("left", "right"),
        ("LEFT", "RIGHT"),
        (".L", ".R"),
        (".l", ".r"),
        ("_L", "_R"),
        ("_l", "_r"),
    )

    for left, right in pairs:
        if left in name:
            candidate = name.replace(left, right)
        elif right in name:
            candidate = name.replace(right, left)
        else:
            continue

        if candidate in available_names:
            return candidate

    return name


def mirror_action(target, action):
    if not target.animation_data:
        target.animation_data_create()

    target.animation_data.action = action
    scene = bpy.context.scene
    old_frame = scene.frame_current
    old_mode = target.mode
    frames = range(
        int(round(action.frame_range[0])),
        int(round(action.frame_range[1])) + 1
    )
    samples = {}
    reflection = Matrix((
        (-1.0, 0.0, 0.0, 0.0),
        (0.0, 1.0, 0.0, 0.0),
        (0.0, 0.0, 1.0, 0.0),
        (0.0, 0.0, 0.0, 1.0),
    ))
    available_names = {bone.name for bone in target.pose.bones}
    hips_name = rig.get_hips_name(target)
    ordered_bones = sorted(
        target.pose.bones,
        key=lambda bone: len(bone.parent_recursive)
    )
    facing_alignment = None

    try:
        rig.make_active(target)
        bpy.ops.object.mode_set(mode='POSE')

        for frame in frames:
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            source_matrices = {
                bone.name: bone.matrix.copy()
                for bone in target.pose.bones
            }
            mirrored_matrices = {}

            for bone in target.pose.bones:
                source_name = flipped_bone_name(bone.name, available_names)
                source_rest = target.data.bones[source_name].matrix_local
                destination_rest = bone.bone.matrix_local
                deformation = (
                    source_matrices[source_name]
                    @ source_rest.inverted()
                )
                mirrored_matrices[bone.name] = (
                    reflection
                    @ deformation
                    @ reflection
                    @ destination_rest
                )

            if facing_alignment is None:
                facing_alignment = (
                    source_matrices[hips_name]
                    @ mirrored_matrices[hips_name].inverted()
                )

            for bone_name in mirrored_matrices:
                mirrored_matrices[bone_name] = (
                    facing_alignment
                    @ mirrored_matrices[bone_name]
                )

            samples[frame] = {}

            for bone in ordered_bones:
                data_bone = bone.bone

                if bone.parent:
                    basis = data_bone.convert_local_to_pose(
                        mirrored_matrices[bone.name],
                        data_bone.matrix_local,
                        parent_matrix=mirrored_matrices[bone.parent.name],
                        parent_matrix_local=bone.parent.bone.matrix_local,
                        invert=True
                    )
                else:
                    basis = data_bone.convert_local_to_pose(
                        mirrored_matrices[bone.name],
                        data_bone.matrix_local,
                        invert=True
                    )

                samples[frame][bone.name] = basis

        for layer in action.layers:
            for strip in layer.strips:
                if not hasattr(strip, 'channelbags'):
                    continue
                for channelbag in strip.channelbags:
                    for fcurve in list(channelbag.fcurves):
                        if fcurve.data_path.startswith('pose.bones['):
                            channelbag.fcurves.remove(fcurve)

        previous_eulers = {}
        previous_quaternions = {}

        for frame in frames:
            scene.frame_set(frame)
            for bone in ordered_bones:
                bone.matrix_basis = samples[frame][bone.name]
                bone.keyframe_insert('location', frame=frame, group=bone.name)
                if bone.rotation_mode == 'QUATERNION':
                    quaternion = bone.rotation_quaternion.copy()
                    previous = previous_quaternions.get(bone.name)
                    if previous is not None and previous.dot(quaternion) < 0.0:
                        quaternion.negate()
                    bone.rotation_quaternion = quaternion
                    previous_quaternions[bone.name] = quaternion.copy()
                    bone.keyframe_insert('rotation_quaternion', frame=frame, group=bone.name)
                elif bone.rotation_mode == 'AXIS_ANGLE':
                    bone.keyframe_insert('rotation_axis_angle', frame=frame, group=bone.name)
                else:
                    euler = bone.rotation_euler.copy()
                    previous = previous_eulers.get(bone.name)
                    if previous is not None:
                        euler.make_compatible(previous)
                    bone.rotation_euler = euler
                    previous_eulers[bone.name] = euler.copy()
                    bone.keyframe_insert('rotation_euler', frame=frame, group=bone.name)
                bone.keyframe_insert('scale', frame=frame, group=bone.name)

            bpy.context.view_layer.update()

        for fcurve in iter_action_fcurves(action):
            if fcurve.data_path.startswith('pose.bones['):
                for key in fcurve.keyframe_points:
                    key.interpolation = 'LINEAR'

    finally:
        if target.mode != 'OBJECT':
            bpy.ops.object.mode_set(mode='OBJECT')
        scene.frame_set(old_frame)
        if old_mode == 'POSE':
            bpy.ops.object.mode_set(mode='POSE')
        bpy.context.view_layer.update()


def rotate_action(target, action, rotation_degrees):
    assign_action_to_target(target, action)
    scene = bpy.context.scene
    old_frame = scene.frame_current
    rotation = Matrix.Rotation(
        math.radians(rotation_degrees),
        4,
        'Z'
    )
    delta_euler = rotation.to_euler('XYZ')
    frame_start = int(round(action.frame_range[0]))
    frame_end = int(round(action.frame_range[1]))

    try:
        for layer in action.layers:
            for strip in layer.strips:
                if not hasattr(strip, 'channelbags'):
                    continue
                for channelbag in strip.channelbags:
                    for fcurve in list(channelbag.fcurves):
                        if fcurve.data_path == 'delta_rotation_euler':
                            channelbag.fcurves.remove(fcurve)

        target.delta_rotation_euler = delta_euler
        target.keyframe_insert(
            data_path='delta_rotation_euler',
            frame=frame_start,
            group='Johan Facing'
        )
        if frame_end != frame_start:
            target.keyframe_insert(
                data_path='delta_rotation_euler',
                frame=frame_end,
                group='Johan Facing'
            )

        print(f"  Facing rotation: {rotation_degrees:.1f} degrees")
    finally:
        scene.frame_set(old_frame)
        bpy.context.view_layer.update()


def apply_mapping_transforms(
    target, action, mirror=False, reverse=False, rotation_degrees=0.0
):
    if mirror:
        mirror_action(target, action)
    if abs(rotation_degrees) > 0.0001:
        rotate_action(target, action, rotation_degrees)
    if reverse:
        reverse_action(action)
    store_transform_metadata(action, mirror, reverse, rotation_degrees)


def prepare_final_name(
    game_action_name
):
    existing = bpy.data.actions.get(
        game_action_name
    )

    if not existing:
        return

    if existing.get(
        GENERATED_PROP,
        False
    ):
        remove_action(
            existing
        )

        return

    raise RuntimeError(
        f"Action '{game_action_name}' already exists "
        f"but was not generated by Johan Asset Pipeline."
    )


def finalize_action(
    action,
    game_action_name,
    source_kind,
    source
):
    if not action_has_keys(
        action
    ):
        raise RuntimeError(
            f"'{game_action_name}' produced "
            f"an empty Action."
        )

    prepare_final_name(
        game_action_name
    )

    action.name = (
        game_action_name
    )

    store_source_metadata(
        action,
        game_action_name,
        source_kind,
        source
    )

    action.use_fake_user = (
        True
    )

    return action


def assign_action_to_target(
    target,
    action
):
    if not target.animation_data:
        target.animation_data_create()

    anim_data = (
        target.animation_data
    )

    anim_data.action = (
        action
    )

    #
    # Blender 4.4+ / Blender 5 uses slotted Actions.
    #
    # Assigning the Action does NOT guarantee Blender selects
    # a slot automatically.
    #
    # Without action_slot, the Action can appear selected in
    # the UI but animate nothing.
    #
    suitable = list(
        anim_data.action_suitable_slots
    )

    if suitable:
        anim_data.action_slot = (
            suitable[0]
        )

    elif hasattr(
        action,
        "slots"
    ) and len(
        action.slots
    ) > 0:
        first_slot = (
            action.slots[0]
        )

        try:
            anim_data.action_slot = (
                first_slot
            )

        except Exception:
            raise RuntimeError(
                f"Action '{action.name}' has no compatible "
                f"animation slot for '{target.name}'."
            )

    if (
        hasattr(
            action,
            "slots"
        )
        and len(action.slots) > 0
        and anim_data.action_slot is None
    ):
        raise RuntimeError(
            f"Action '{action.name}' was assigned but "
            f"Blender did not assign an Action Slot."
        )

    return anim_data.action_slot


def import_source(filepath):
    objects_before = set(
        bpy.data.objects
    )

    actions_before = set(
        bpy.data.actions
    )

    result = bpy.ops.wm.fbx_import(
        filepath=filepath,
        use_custom_props=True,
        use_custom_props_enum_as_string=True,
        ignore_leaf_bones=False,
        validate_meshes=True,
        use_anim=True
    )

    if 'FINISHED' not in result:
        raise RuntimeError(
            f"FBX import failed:\n"
            f"{filepath}"
        )

    imported_objects = [
        obj
        for obj in bpy.data.objects
        if obj not in objects_before
    ]

    imported_actions = [
        action
        for action in bpy.data.actions
        if action not in actions_before
    ]

    source = None

    for obj in imported_objects:
        if obj.type != 'ARMATURE':
            continue

        if obj.data.bones.get(
            "mixamorig:Hips"
        ):
            source = (
                obj
            )

            break

    if not source:
        cleanup_import(
            imported_objects,
            imported_actions
        )

        raise RuntimeError(
            f"Imported FBX contains no Mixamo armature:\n"
            f"{filepath}"
        )

    source_action = None

    if (
        source.animation_data
        and source.animation_data.action
    ):
        source_action = (
            source.animation_data.action
        )

    if not source_action:
        for action in imported_actions:
            if action_has_keys(
                action
            ):
                source_action = (
                    action
                )

                break

    if not source_action:
        cleanup_import(
            imported_objects,
            imported_actions
        )

        raise RuntimeError(
            f"Imported Mixamo FBX contains no usable Action:\n"
            f"{filepath}"
        )

    assign_action_to_target(
        source,
        source_action
    )

    return (
        source,
        source_action,
        imported_objects,
        imported_actions
    )


def cleanup_import(
    imported_objects,
    imported_actions
):
    for obj in list(
        imported_objects
    ):
        if obj.name in bpy.data.objects:
            bpy.data.objects.remove(
                obj,
                do_unlink=True
            )

    for action in list(
        imported_actions
    ):
        if action.name not in bpy.data.actions:
            continue

        if action.get(
            GENERATED_PROP,
            False
        ):
            continue

        try:
            bpy.data.actions.remove(
                action
            )

        except Exception:
            pass


def remap_action_for_target(action, target):
    rig_type = rig.get_rig_type(target)
    prefix = 'pose.bones["'
    missing = set()
    ignored_missing = set()
    ignored_paths = set()

    for fcurve in iter_action_fcurves(action):
        path = fcurve.data_path

        if not path.startswith(prefix):
            continue

        source_name = path[len(prefix):].split('"]', 1)[0]
        target_name = source_name

        if rig_type == rig.RIG_MESHY and source_name.startswith("mixamorig:"):
            target_name = source_name[len("mixamorig:"):]

        if not target.data.bones.get(target_name):
            if is_required_humanoid_bone(target_name):
                missing.add(target_name)
            else:
                ignored_missing.add(target_name)
                ignored_paths.add(path)
            continue

        if target_name != source_name:
            fcurve.data_path = path.replace(
                f'pose.bones["{source_name}"]',
                f'pose.bones["{target_name}"]',
                1
            )

    removed = remove_action_paths(action, ignored_paths)

    if removed:
        print(
            f"  Removed {removed} accessory/finger curve(s) for bones absent "
            f"from {rig.get_rig_display_name(target)}: "
            + ", ".join(sorted(ignored_missing, key=str.casefold))
        )

    if missing:
        raise RuntimeError(
            f"Action '{action.name}' references bones missing from "
            f"{rig.get_rig_display_name(target)}: "
            + ", ".join(sorted(missing, key=str.casefold))
        )


def remove_meshy_object_transform_curves(action, target):
    if rig.get_rig_type(target) != rig.RIG_MESHY:
        return 0

    object_paths = {
        "location",
        "rotation_euler",
        "rotation_quaternion",
        "rotation_axis_angle",
        "scale",
    }
    removed = 0

    for layer in action.layers:
        for strip in layer.strips:
            if not hasattr(strip, "channelbags"):
                continue

            for channelbag in strip.channelbags:
                for fcurve in list(channelbag.fcurves):
                    if fcurve.data_path not in object_paths:
                        continue

                    channelbag.fcurves.remove(fcurve)
                    removed += 1

    if removed:
        print(
            f"  Removed {removed} Meshy armature-object transform curve(s); "
            "pose-bone animation preserved"
        )

    return removed


def build_mixamo_animation(
    target,
    filepath,
    game_action_name,
    mirror=False,
    reverse=False,
    rotation_degrees=0.0
):
    source = None
    source_action = None

    imported_objects = []
    imported_actions = []

    try:
        (
            source,
            source_action,
            imported_objects,
            imported_actions
        ) = import_source(
            filepath
        )

        action = (
            source_action.copy()
        )

        remove_meshy_object_transform_curves(action, target)
        remap_action_for_target(action, target)

        finalize_action(
            action,
            game_action_name,
            'FILE',
            filepath
        )

        assign_action_to_target(
            target,
            action
        )

        bpy.context.view_layer.update()

        apply_mapping_transforms(target, action, mirror, reverse, rotation_degrees)

        correction_count = (
            corrections.apply_action_corrections(
                target,
                action
            )
        )

        normalize_action_ground_height(
            target,
            action
        )

        if correction_count:
            print(
                f"  Applied "
                f"{correction_count} "
                f"wrist correction(s)"
            )

        return (
            action
        )

    finally:
        if (
            source
            and source.animation_data
        ):
            source.animation_data.action = (
                None
            )

        cleanup_import(
            imported_objects,
            imported_actions
        )


def append_action_curves(destination_action, source_action, frame_offset):
    def get_channelbag(action):
        for layer in action.layers:
            for strip in layer.strips:
                if hasattr(strip, "channelbags") and len(strip.channelbags):
                    return strip.channelbags[0]

        raise RuntimeError(f"Action '{action.name}' contains no channels.")

    destination = get_channelbag(destination_action)
    source = get_channelbag(source_action)

    for source_curve in source.fcurves:
        destination_curve = destination.fcurves.find(
            source_curve.data_path,
            index=source_curve.array_index
        )

        if not destination_curve:
            destination_curve = destination.fcurves.new(
                source_curve.data_path,
                index=source_curve.array_index
            )

        for source_key in source_curve.keyframe_points:
            key = destination_curve.keyframe_points.insert(
                source_key.co.x + frame_offset,
                source_key.co.y,
                options={'FAST'}
            )
            key.handle_left = (
                source_key.handle_left.x + frame_offset,
                source_key.handle_left.y
            )
            key.handle_right = (
                source_key.handle_right.x + frame_offset,
                source_key.handle_right.y
            )
            key.handle_left_type = source_key.handle_left_type
            key.handle_right_type = source_key.handle_right_type
            key.interpolation = source_key.interpolation
            key.easing = source_key.easing
            key.type = source_key.type

        destination_curve.update()


def build_mixamo_combo(
    target, filepath, game_action_name, mirror=False, reverse=False,
    rotation_degrees=0.0
):
    try:
        with open(filepath, "r", encoding="utf-8") as stream:
            definition = json.load(stream)
    except (OSError, ValueError) as error:
        raise RuntimeError(f"Could not read animation combination:\n{error}")

    sources = definition.get("sources", [])

    if not isinstance(sources, list) or len(sources) < 2:
        raise RuntimeError(
            "A .combo.json animation requires at least two source FBX files."
        )

    combo_folder = os.path.dirname(filepath)
    resolved_sources = [
        os.path.normpath(os.path.join(combo_folder, source))
        for source in sources
    ]

    for source in resolved_sources:
        if not os.path.isfile(source):
            raise RuntimeError(f"Combined animation source does not exist:\n{source}")

    all_objects = []
    all_actions = []
    imported_armatures = []

    try:
        first_armature, first_action, objects, actions = import_source(
            resolved_sources[0]
        )
        imported_armatures.append(first_armature)
        all_objects.extend(objects)
        all_actions.extend(actions)
        combined = first_action.copy()
        current_end = float(first_action.frame_range[1])

        for source_path in resolved_sources[1:]:
            armature, source_action, objects, actions = import_source(source_path)
            imported_armatures.append(armature)
            all_objects.extend(objects)
            all_actions.extend(actions)
            source_start = float(source_action.frame_range[0])
            frame_offset = current_end + 1.0 - source_start
            append_action_curves(combined, source_action, frame_offset)
            current_end = float(source_action.frame_range[1]) + frame_offset

        remove_meshy_object_transform_curves(combined, target)
        remap_action_for_target(combined, target)
        finalize_action(combined, game_action_name, 'FILE', filepath)
        combined["johan_combined_sources"] = json.dumps(sources)
        assign_action_to_target(target, combined)
        bpy.context.view_layer.update()

        apply_mapping_transforms(target, combined, mirror, reverse, rotation_degrees)

        correction_count = corrections.apply_action_corrections(
            target,
            combined
        )

        if correction_count:
            print(f"  Applied {correction_count} wrist correction(s)")

        normalize_action_ground_height(target, combined)
        print(
            f"  Combined {len(sources)} sources; "
            f"frame range {combined.frame_range[0]:.0f} - "
            f"{combined.frame_range[1]:.0f}"
        )
        return combined

    finally:
        for armature in imported_armatures:
            try:
                if armature.animation_data:
                    armature.animation_data.action = None
            except ReferenceError:
                pass

        cleanup_import(all_objects, all_actions)


def build_mixamo_source(
    target, filepath, game_action_name, mirror=False, reverse=False,
    rotation_degrees=0.0
):
    if filepath.lower().endswith(".combo.json"):
        return build_mixamo_combo(
            target, filepath, game_action_name, mirror, reverse, rotation_degrees
        )

    return build_mixamo_animation(
        target, filepath, game_action_name, mirror, reverse, rotation_degrees
    )


def build_local_action(
    target, source_action, game_action_name, mirror=False, reverse=False,
    rotation_degrees=0.0
):
    if not source_action:
        raise RuntimeError(f"{game_action_name} has no local source Action.")

    if source_action.name == game_action_name:
        raise RuntimeError(
            f"Source Action '{source_action.name}' has the same name as its "
            "canonical game Action. Rename the source Action first."
        )

    source_action.use_fake_user = True
    action = source_action.copy()

    try:
        remove_meshy_object_transform_curves(action, target)
        remap_action_for_target(action, target)
        finalize_action(action, game_action_name, 'ACTION', source_action)
        assign_action_to_target(target, action)
        bpy.context.view_layer.update()

        apply_mapping_transforms(target, action, mirror, reverse, rotation_degrees)

        correction_count = corrections.apply_action_corrections(
            target,
            action
        )

        normalize_action_ground_height(target, action)

        if correction_count:
            print(f"  Applied {correction_count} bone correction(s)")

        return action
    except Exception:
        if action.name in bpy.data.actions:
            remove_action(action)
        raise


def restore_reference(
    target,
    ctx,
    reference
):
    rig.make_active(
        target
    )

    ctx.selected_source = (
        reference
    )

    ctx.setting_disable_drivers = (
        False
    )

    ctx.update_drivers()

    bpy.context.view_layer.update()


def build_sorceress_animation(
    target,
    ctx,
    baking,
    reference,
    filepath,
    game_action_name,
    mirror=False,
    reverse=False,
    rotation_degrees=0.0
):
    source = None
    source_action = None

    imported_objects = []
    imported_actions = []

    try:
        (
            source,
            source_action,
            imported_objects,
            imported_actions
        ) = import_source(
            filepath
        )

        source.scale = (
            reference.scale.copy()
        )

        source_action.name = (
            f"{source.name}|"
            f"{TEMP_PREFIX}"
            f"{game_action_name}"
        )

        rig.make_active(
            target
        )

        ctx.selected_source = (
            source
        )

        ctx.setting_disable_drivers = (
            False
        )

        ctx.setting_bake_step = (
            1.0
        )

        ctx.setting_bake_linear = (
            True
        )

        ctx.setting_bake_mapped_bones_only = (
            True
        )

        ctx.update_drivers()

        bpy.context.view_layer.update()

        baking.transfer_anim(
            ctx
        )

        action = (
            target.animation_data.action
        )

        if not action:
            raise RuntimeError(
                f"'{game_action_name}' produced "
                f"no target Action."
            )

        if action == source_action:
            raise RuntimeError(
                f"'{game_action_name}' incorrectly "
                f"references its source Action."
            )

        finalize_action(
            action,
            game_action_name,
            'FILE',
            filepath
        )

        ctx.setting_disable_drivers = (
            True
        )

        ctx.update_drivers()

        bpy.context.view_layer.update()

        apply_mapping_transforms(target, action, mirror, reverse, rotation_degrees)

        correction_count = (
            corrections.apply_action_corrections(
                target,
                action
            )
        )

        normalize_action_ground_height(
            target,
            action
        )

        if correction_count:
            print(
                f"  Applied "
                f"{correction_count} "
                f"wrist correction(s)"
            )

        restore_reference(
            target,
            ctx,
            reference
        )

        assign_action_to_target(
            target,
            action
        )

        return (
            action
        )

    finally:
        if (
            source
            and source.name in bpy.data.objects
        ):
            restore_reference(
                target,
                ctx,
                reference
            )

            if source.animation_data:
                source.animation_data.action = (
                    None
                )

        cleanup_import(
            imported_objects,
            imported_actions
        )


def set_action_for_preview(
    target,
    scene,
    action
):
    target.data.pose_position = (
        'POSE'
    )

    # Do not let an object-delta value evaluated by the previously previewed
    # Action leak into an Action that has no facing curves of its own.
    target.delta_rotation_euler = (0.0, 0.0, 0.0)

    slot = assign_action_to_target(
        target,
        action
    )

    frame_start = int(
        round(
            action.frame_range[0]
        )
    )

    frame_end = int(
        round(
            action.frame_range[1]
        )
    )

    scene.frame_start = (
        frame_start
    )

    scene.frame_end = (
        frame_end
    )

    scene.frame_set(
        frame_start
    )

    rig.make_active(
        target
    )

    bpy.context.view_layer.update()

    print(
        f"Preview Action: "
        f"{action.name}"
    )

    print(
        f"Frame range: "
        f"{frame_start} - {frame_end}"
    )

    if slot:
        print(
            f"Action Slot: "
            f"{slot.identifier}"
        )

    else:
        print(
            "Action Slot: none"
        )


def build_single_mapped_animation(
    scene,
    game_action_name,
    force=False
):
    mapping = (
        animation_sets.get_mapping(
            scene,
            game_action_name
        )
    )

    if not mapping:
        raise RuntimeError(
            f"Game action '{game_action_name}' "
            f"does not exist."
        )

    if not animation_sets.mapping_has_source(mapping):
        raise RuntimeError(
            f"{game_action_name} has no "
            f"source animation assigned."
        )

    source_kind = mapping.source_kind

    if source_kind == 'ACTION':
        source = mapping.source_action
        source_label = f"This File / {source.name}"
    else:
        root = paths.get_animations_folder()

        if not root:
            raise RuntimeError("Animations folder could not be determined.")

        source = os.path.join(root, mapping.source_path)

        if not os.path.isfile(source):
            raise RuntimeError(f"Animation file does not exist:\n{source}")

        source_label = source

    target = (
        rig.get_target()
    )

    rig_type = (
        rig.get_rig_type(
            target
        )
    )

    if rig_type == rig.RIG_UNKNOWN:
        raise RuntimeError(
            "RiggedMesh does not contain a supported "
            "Mixamo, Meshy, or Sorceress skeleton."
        )

    existing = (
        bpy.data.actions.get(
            game_action_name
        )
    )

    if (
        not force
        and action_is_current(
            existing,
            game_action_name,
            source_kind,
            source,
            mapping.mirror_animation,
            mapping.reverse_animation,
            mapping.rotation_degrees
        )
    ):
        print(
            f"{game_action_name}: "
            f"already current, reusing."
        )

        set_action_for_preview(
            target,
            scene,
            existing
        )

        return (
            existing,
            False
        )

    print()
    print(
        "========================================"
    )
    print(
        f"BUILD PREVIEW: "
        f"{game_action_name}"
    )
    print(
        "========================================"
    )
    print(
        "Source:",
        source_label
    )

    if target.animation_data:
        target.animation_data.action = (
            None
        )

    cleanup_temp_actions()

    if source_kind == 'ACTION':
        print(f"{rig.get_rig_display_name(target)} target: copying local Action.")
        action = build_local_action(
            target, source, game_action_name,
            mapping.mirror_animation, mapping.reverse_animation,
            mapping.rotation_degrees
        )

    elif rig.uses_direct_humanoid_actions(target):
        print(
            f"{rig.get_rig_display_name(target)} target: "
            "direct humanoid mapping."
        )

        action = (
            build_mixamo_source(
                target,
                source,
                game_action_name,
                mapping.mirror_animation,
                mapping.reverse_animation,
                mapping.rotation_degrees
            )
        )

    else:
        print(
            "Sorceress target: "
            "restoring retarget setup."
        )

        (
            target,
            reference
        ) = (
            retarget.restore_retarget_setup()
        )

        ctx = (
            target.retargeting_context
        )

        baking = (
            get_baking_module()
        )

        restore_reference(
            target,
            ctx,
            reference
        )

        action = (
            build_sorceress_animation(
                target,
                ctx,
                baking,
                reference,
                source,
                game_action_name,
                mapping.mirror_animation,
                mapping.reverse_animation,
                mapping.rotation_degrees
            )
        )

        rig.make_active(
            target
        )

        ctx.setting_disable_drivers = (
            True
        )

        ctx.update_drivers()

    cleanup_temp_actions()

    set_action_for_preview(
        target,
        scene,
        action
    )

    print(
        f"Built "
        f"{game_action_name}: "
        f"{action_keyframe_count(action)} keys"
    )

    print(
        "Selected for preview."
    )

    print(
        "========================================"
    )

    return (
        action,
        True
    )


def validate_results(
    expected_names
):
    missing = []
    empty = []

    for name in expected_names:
        action = (
            bpy.data.actions.get(
                name
            )
        )

        if not action:
            missing.append(
                name
            )

            continue

        if not action.get(
            GENERATED_PROP,
            False
        ):
            missing.append(
                name
            )

            continue

        if not action_has_keys(
            action
        ):
            empty.append(
                name
            )

    if (
        not missing
        and not empty
    ):
        return

    message = (
        "Animation build validation failed."
    )

    if missing:
        message += (
            "\nMissing: "
            + ", ".join(
                missing
            )
        )

    if empty:
        message += (
            "\nEmpty: "
            + ", ".join(
                empty
            )
        )

    raise RuntimeError(
        message
    )


def select_export_hierarchy(
    target
):
    bpy.ops.object.select_all(
        action='DESELECT'
    )

    target.select_set(
        True
    )

    for child in target.children_recursive:
        child.select_set(
            True
        )

    bpy.context.view_layer.objects.active = (
        target
    )


def export_glb(
    target
):
    output_path = (
        paths.get_output_glb_path()
    )

    if not output_path:
        raise RuntimeError(
            "Could not determine GLB output path."
        )

    os.makedirs(
        os.path.dirname(
            output_path
        ),
        exist_ok=True
    )

    select_export_hierarchy(
        target
    )

    result = (
        bpy.ops.export_scene.gltf(
            filepath=output_path,
            export_format='GLB',
            use_selection=True,
            export_animations=True,
            export_animation_mode='ACTIONS'
        )
    )

    if 'FINISHED' not in result:
        raise RuntimeError(
            "GLB export failed."
        )

    return (
        output_path
    )


def build_mapped_animations(
    scene=None,
    export=False,
    force=False
):
    if scene is None:
        scene = bpy.context.scene

    animation_sets.validate_mappings(
        scene
    )

    sources = (
        animation_sets.get_selected_animation_sources(
            scene
        )
    )

    if not sources:
        raise RuntimeError(
            "No mapped game actions are enabled."
        )

    target = (
        rig.get_target()
    )

    rig_type = (
        rig.get_rig_type(
            target
        )
    )

    if rig_type == rig.RIG_UNKNOWN:
        raise RuntimeError(
            "RiggedMesh does not contain a supported "
            "Mixamo, Meshy, or Sorceress skeleton."
        )

    expected_names = [
        game_action_name
        for (
            game_action_name,
            source_kind,
            source,
            folder_name
        ) in sources
    ]

    jobs = []

    for (
        game_action_name,
        source_kind,
        source,
        folder_name
    ) in sources:
        mapping = animation_sets.get_mapping(scene, game_action_name)
        existing = (
            bpy.data.actions.get(
                game_action_name
            )
        )

        if not force and action_is_current(
            existing,
            game_action_name,
            source_kind,
            source,
            mapping.mirror_animation,
            mapping.reverse_animation,
            mapping.rotation_degrees
        ):
            continue

        jobs.append((
            game_action_name,
            source_kind,
            source,
            folder_name,
            mapping.mirror_animation,
            mapping.reverse_animation,
            mapping.rotation_degrees,
        ))

    print()
    print(
        "========================================"
    )
    print(
        "JOHAN ANIMATION BUILD"
    )
    print(
        "========================================"
    )
    print(
        f"Mapped actions: "
        f"{len(sources)}"
    )
    print(
        f"Need rebuild:  "
        f"{len(jobs)}"
    )
    print(
        f"Reuse:         "
        f"{len(sources) - len(jobs)}"
    )

    cleanup_temp_actions()

    window_manager = (
        bpy.context.window_manager
    )

    window_manager.progress_begin(
        0,
        max(
            len(jobs),
            1
        )
    )

    try:
        if rig.uses_direct_humanoid_actions(target):
            for (
                index,
                (
                    game_action_name,
                    source_kind,
                    source,
                    folder_name,
                    mirror,
                    reverse,
                    rotation_degrees
                )
            ) in enumerate(
                jobs,
                1
            ):
                window_manager.progress_update(
                    index - 1
                )

                print()
                print(
                    f"[Build "
                    f"{index}/{len(jobs)}] "
                    f"{game_action_name}"
                )

                if target.animation_data:
                    target.animation_data.action = (
                        None
                    )

                if source_kind == 'ACTION':
                    action = build_local_action(target, source, game_action_name, mirror, reverse, rotation_degrees)
                else:
                    action = build_mixamo_source(target, source, game_action_name, mirror, reverse, rotation_degrees)

                print(
                    f"  OK -> "
                    f"{action.name} "
                    f"({action_keyframe_count(action)} keys)"
                )

                window_manager.progress_update(
                    index
                )

        else:
            file_jobs = [job for job in jobs if job[1] == 'FILE']
            ctx = None
            baking = None
            reference = None

            if file_jobs:
                (
                    target,
                    reference
                ) = (
                    retarget.restore_retarget_setup()
                )

                ctx = (
                    target.retargeting_context
                )

                baking = (
                    get_baking_module()
                )

                restore_reference(
                    target,
                    ctx,
                    reference
                )

            for (
                index,
                (
                    game_action_name,
                    source_kind,
                    source,
                    folder_name,
                    mirror,
                    reverse,
                    rotation_degrees
                )
            ) in enumerate(
                jobs,
                1
            ):
                window_manager.progress_update(index - 1)
                print()
                print(f"[Build {index}/{len(jobs)}] {game_action_name}")

                if target.animation_data:
                    target.animation_data.action = None

                if source_kind == 'ACTION':
                    action = build_local_action(target, source, game_action_name, mirror, reverse, rotation_degrees)
                else:
                    action = build_sorceress_animation(
                        target,
                        ctx,
                        baking,
                        reference,
                        source,
                        game_action_name,
                        mirror,
                        reverse,
                        rotation_degrees
                    )

                print(
                    f"  OK -> {action.name} "
                    f"({action_keyframe_count(action)} keys)"
                )
                window_manager.progress_update(index)

            if file_jobs:
                rig.make_active(
                    target
                )

                ctx.setting_disable_drivers = (
                    True
                )

                ctx.update_drivers()

    finally:
        window_manager.progress_end()

        cleanup_temp_actions()

    validate_results(
        expected_names
    )

    first_action = (
        bpy.data.actions.get(
            expected_names[0]
        )
    )

    if first_action:
        set_action_for_preview(
            target,
            scene,
            first_action
        )

    output_path = (
        None
    )

    if export:
        output_path = (
            export_glb(
                target
            )
        )

    return (
        expected_names,
        output_path,
        len(jobs)
    )


def build_active_animations():
    return (
        build_mapped_animations(
            bpy.context.scene,
            export=False
        )
    )


class JOHAN_OT_build_active_animations(
    bpy.types.Operator
):
    bl_idname = (
        "johan.build_active_animations"
    )

    bl_label = (
        "Build / Update All Mapped"
    )

    bl_description = (
        "Build every missing or changed enabled "
        "game-action animation"
    )

    def execute(self, context):
        return execute_mapped_build(self, context, False)


def save_built_animation_as_source(scene, game_action_name):
    mapping = animation_sets.get_mapping(scene, game_action_name)

    if not mapping:
        raise RuntimeError(f"Animation mapping '{game_action_name}' was not found.")

    action = bpy.data.actions.get(game_action_name)

    if not action or not action.get(GENERATED_PROP, False):
        raise RuntimeError(
            f"'{game_action_name}' has no built animation to save."
        )

    saved = action.copy()
    saved.name = f"{game_action_name}_Edited_Source"
    saved.use_fake_user = True

    for key in list(saved.keys()):
        if key.startswith("johan_"):
            del saved[key]

    saved["johan_saved_animation_source"] = True
    saved["johan_saved_game_action"] = game_action_name

    mapping.source_kind = 'ACTION'
    mapping.source_action = saved
    mapping.source_path = ""
    mapping.mirror_animation = False
    mapping.reverse_animation = False
    mapping.rotation_degrees = 0.0
    mapping.enabled = True

    target = rig.get_target()
    corrections.clear_action_corrections(target, game_action_name)

    store_source_metadata(
        action,
        game_action_name,
        'ACTION',
        saved
    )
    store_transform_metadata(action, False, False, 0.0)

    print(
        f"Saved edited '{game_action_name}' as in-file source "
        f"Action '{saved.name}'."
    )
    return saved


class JOHAN_OT_save_built_animation_as_source(bpy.types.Operator):
    bl_idname = "johan.save_built_animation_as_source"
    bl_label = "Save Built as Source"
    bl_description = (
        "Preserve the edited built Action as a new in-file source and use it "
        "for future rebuilds"
    )

    action_name: bpy.props.StringProperty()

    def execute(self, context):
        try:
            saved = save_built_animation_as_source(
                context.scene,
                self.action_name
            )
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Saved edits as source Action '{saved.name}'."
        )
        return {'FINISHED'}


def apply_current_animation_transform(scene):
    target = rig.get_target()

    if not target.animation_data or not target.animation_data.action:
        raise RuntimeError("Preview a built animation first.")

    action = target.animation_data.action
    mapping = animation_sets.get_mapping(scene, action.name)

    if not mapping:
        raise RuntimeError(
            f"Active Action '{action.name}' is not a canonical animation mapping."
        )

    mirror = bool(mapping.mirror_animation)
    reverse = bool(mapping.reverse_animation)
    rotation_degrees = float(mapping.rotation_degrees)

    # Transform the visible Action in place.  This preserves every manual key
    # edit and avoids invalidating Blender RNA references by deleting/replacing
    # the active Action during the operation.
    apply_mapping_transforms(
        target,
        action,
        mirror,
        reverse,
        rotation_degrees
    )
    set_action_for_preview(target, scene, action)

    # The transformed Action becomes the new source.  Saving resets the UI
    # transform controls to zero because the result is now baked into it.
    final_source = save_built_animation_as_source(scene, action.name)
    set_action_for_preview(target, scene, action)

    return action, final_source


class JOHAN_OT_apply_current_animation_transform(bpy.types.Operator):
    bl_idname = "johan.apply_current_animation_transform"
    bl_label = "Apply to Current Animation"
    bl_description = (
        "Protect current manual edits, apply Mirror, Reverse and Facing, "
        "then save the result as the new in-file source"
    )

    def execute(self, context):
        try:
            action, source = apply_current_animation_transform(context.scene)
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Applied transform and saved '{source.name}'."
        )
        return {'FINISHED'}

def execute_mapped_build(operator, context, force):
    try:
        names, output_path, rebuilt_count = build_mapped_animations(
            context.scene,
            export=False,
            force=force
        )
    except Exception as error:
        print()
        print("========================================")
        print("JOHAN PIPELINE BUILD FAILED")
        print("========================================")
        print(str(error))
        operator.report({'ERROR'}, str(error))
        return {'CANCELLED'}

    if rebuilt_count == 0:
        operator.report({'INFO'}, "All mapped animations are current.")
    else:
        operator.report(
            {'INFO'},
            f"Built {rebuilt_count} animation(s); "
            f"{len(names) - rebuilt_count} reused."
        )

    return {'FINISHED'}


class JOHAN_OT_rebuild_all_animations(bpy.types.Operator):
    bl_idname = "johan.rebuild_all_animations"
    bl_label = "Rebuild Everything"
    bl_description = "Force every enabled mapped animation to rebuild"

    def execute(self, context):
        return execute_mapped_build(self, context, True)


classes = (
    JOHAN_OT_build_active_animations,
    JOHAN_OT_rebuild_all_animations,
    JOHAN_OT_save_built_animation_as_source,
    JOHAN_OT_apply_current_animation_transform,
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
