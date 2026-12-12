import bpy
import os
from mathutils import Matrix, Vector

from . import defaults
from . import paths
from . import rig


RIGHT_ROOT_NAME = "RIGHT_ROOT"
LEFT_ROOT_NAME = "LEFT_ROOT"

PROP_HAND = "johan_attachment_hand"
PROP_MATRIX = "johan_attachment_matrix"
PROP_SIDE = "johan_attachment_side"

SIDE_RIGHT = "RIGHT"
SIDE_LEFT = "LEFT"


def get_armature():
    return rig.get_target()


def get_equipment_root(name):
    obj = bpy.data.objects.get(name)

    if not obj:
        raise RuntimeError(f"Could not find equipment root '{name}'.")

    return obj


def get_hand_bone(armature, hand_name):
    bone = armature.data.bones.get(hand_name)

    if not bone:
        raise RuntimeError(f"Could not find bone '{hand_name}'.")

    return bone


def get_side_hand_name(armature, side):
    if side == SIDE_RIGHT:
        return rig.get_right_hand_name(armature)

    if side == SIDE_LEFT:
        return rig.get_left_hand_name(armature)

    raise RuntimeError(f"Unknown equipment side '{side}'.")


def get_root_side(root_name):
    if root_name == RIGHT_ROOT_NAME:
        return SIDE_RIGHT

    if root_name == LEFT_ROOT_NAME:
        return SIDE_LEFT

    raise RuntimeError(f"Could not determine equipment side for '{root_name}'.")


def resolve_attachment_hand(armature, equipment, root_name, hand_name=None):
    side = equipment.get(PROP_SIDE, "") or get_root_side(root_name)
    current_hand_name = get_side_hand_name(armature, side)

    # Always prefer the semantic side on the current rig instead of trusting
    # a Mixamo- or Meshy-specific bone name stored by an earlier session.
    equipment[PROP_SIDE] = side
    equipment[PROP_HAND] = current_hand_name
    return current_hand_name


def matrix_to_list(matrix):
    return [value for row in matrix for value in row]


def list_to_matrix(values):
    if len(values) != 16:
        raise RuntimeError("Stored attachment matrix does not contain 16 values.")

    return Matrix((
        values[0:4],
        values[4:8],
        values[8:12],
        values[12:16],
    ))


def detach_keep_transform(equipment):
    world = equipment.matrix_world.copy()

    equipment.parent = None
    equipment.parent_type = 'OBJECT'
    equipment.parent_bone = ""
    equipment.matrix_world = world

    bpy.context.view_layer.update()


def delete_object_hierarchy(root):
    children = list(root.children_recursive)

    for obj in reversed(children):
        if obj.name in bpy.data.objects:
            bpy.data.objects.remove(obj, do_unlink=True)

    if root.name in bpy.data.objects:
        bpy.data.objects.remove(root, do_unlink=True)


def get_import_roots(imported_objects):
    imported_set = set(imported_objects)

    roots = [
        obj
        for obj in imported_objects
        if obj.parent not in imported_set
    ]

    return roots


def create_equipment_root(root_name):
    old = bpy.data.objects.get(root_name)

    if old:
        raise RuntimeError(
            f"'{root_name}' already exists. "
            "Delete it or use Detach For Editing instead of importing another item."
        )

    root = bpy.data.objects.new(root_name, None)
    bpy.context.collection.objects.link(root)

    root.empty_display_type = 'PLAIN_AXES'
    root.empty_display_size = 0.15

    return root


def parent_import_to_root(imported_objects, root):
    roots = get_import_roots(imported_objects)

    if not roots:
        raise RuntimeError("Imported equipment contains no root objects.")

    for obj in roots:
        world = obj.matrix_world.copy()
        obj.parent = root
        obj.matrix_world = world

    bpy.context.view_layer.update()


def place_import_near_hand(imported_objects, root, hand_name):
    armature = get_armature()
    bone = get_hand_bone(armature, hand_name)

    old_pose_position = armature.data.pose_position

    try:
        armature.data.pose_position = 'REST'
        bpy.context.view_layer.update()

        hand_world = armature.matrix_world @ bone.matrix_local
        hand_position = hand_world.translation

        #
        # Find the imported hierarchy's current world-space origin.
        #
        imported_roots = [
            obj
            for obj in imported_objects
            if obj.parent == root
        ]

        if not imported_roots:
            raise RuntimeError(
                "Could not find imported equipment roots under the attachment root."
            )

        #
        # Use the combined world-space center of the imported objects as the
        # rough placement reference.
        #
        points = []

        for obj in imported_objects:
            if obj.type != 'MESH':
                continue

            for corner in obj.bound_box:
                points.append(
                    obj.matrix_world @ Vector(corner)
                )

        if points:
            minimum = Vector((
                min(p.x for p in points),
                min(p.y for p in points),
                min(p.z for p in points),
            ))

            maximum = Vector((
                max(p.x for p in points),
                max(p.y for p in points),
                max(p.z for p in points),
            ))

            equipment_center = (
                minimum + maximum
            ) * 0.5

        else:
            equipment_center = imported_roots[0].matrix_world.translation.copy()

        delta = hand_position - equipment_center

        #
        # Move only the imported equipment hierarchy.
        # RIGHT_ROOT / LEFT_ROOT remain identity at world origin.
        #
        for obj in imported_roots:
            matrix = obj.matrix_world.copy()
            matrix.translation += delta
            obj.matrix_world = matrix

        bpy.context.view_layer.update()

    finally:
        armature.data.pose_position = old_pose_position
        bpy.context.view_layer.update()


def import_equipment(filepath, root_name, hand_name):
    if not os.path.isfile(filepath):
        raise RuntimeError(f"Equipment file does not exist:\n{filepath}")

    root = create_equipment_root(root_name)

    objects_before = set(bpy.data.objects)

    try:
        bpy.ops.import_scene.gltf(
            filepath=filepath
        )

        imported_objects = [
            obj
            for obj in bpy.data.objects
            if obj not in objects_before
        ]

        if not imported_objects:
            raise RuntimeError(
                f"Import produced no objects:\n{filepath}"
            )

        parent_import_to_root(
            imported_objects,
            root
        )

        place_import_near_hand(
            imported_objects,
            root,
            hand_name
        )

        root["johan_equipment_source"] = filepath

        return root

    except Exception:
        #
        # Remove anything created during a failed import.
        #
        imported_objects = [
            obj
            for obj in bpy.data.objects
            if obj not in objects_before
        ]

        for obj in imported_objects:
            if obj.name in bpy.data.objects:
                bpy.data.objects.remove(
                    obj,
                    do_unlink=True
                )

        if root.name in bpy.data.objects:
            bpy.data.objects.remove(
                root,
                do_unlink=True
            )

        raise


def record_attachment(root_name, hand_name):
    armature = get_armature()
    equipment = get_equipment_root(root_name)
    bone = get_hand_bone(armature, hand_name)

    if equipment.parent:
        raise RuntimeError(
            f"'{root_name}' is currently attached. "
            "Use Detach For Editing first."
        )

    hand_world = armature.matrix_world @ bone.matrix_local
    offset = hand_world.inverted() @ equipment.matrix_world

    equipment[PROP_SIDE] = get_root_side(root_name)
    equipment[PROP_HAND] = hand_name
    equipment[PROP_MATRIX] = matrix_to_list(offset)


def attach_equipment(root_name, hand_name):
    armature = get_armature()
    equipment = get_equipment_root(root_name)

    if PROP_MATRIX not in equipment:
        raise RuntimeError(
            f"'{root_name}' has no recorded attachment. "
            "Position it correctly and use Record & Attach first."
        )

    hand_name = resolve_attachment_hand(
        armature,
        equipment,
        root_name,
        hand_name
    )

    bone = get_hand_bone(
        armature,
        hand_name
    )

    offset = list_to_matrix(
        equipment[PROP_MATRIX]
    )

    detach_keep_transform(
        equipment
    )

    hand_world = (
        armature.matrix_world
        @ bone.matrix_local
    )

    correct_world = (
        hand_world
        @ offset
    )

    equipment.matrix_world = correct_world
    bpy.context.view_layer.update()

    correct_world = equipment.matrix_world.copy()

    equipment.parent = armature
    equipment.parent_type = 'BONE'
    equipment.parent_bone = hand_name
    equipment.matrix_world = correct_world

    equipment[PROP_HAND] = hand_name

    bpy.context.view_layer.update()


def record_and_attach(root_name, hand_name):
    armature = get_armature()
    old_pose_position = armature.data.pose_position

    try:
        armature.data.pose_position = 'REST'
        bpy.context.view_layer.update()

        record_attachment(
            root_name,
            hand_name
        )

        attach_equipment(
            root_name,
            hand_name
        )

    finally:
        armature.data.pose_position = old_pose_position
        bpy.context.view_layer.update()


def detach_equipment(root_name):
    equipment = bpy.data.objects.get(
        root_name
    )

    if not equipment:
        return False

    detach_keep_transform(
        equipment
    )

    return True


def get_equipment_files():
    folder = paths.get_equipment_folder()

    if not folder or not os.path.isdir(folder):
        return []

    files = [
        name
        for name in os.listdir(folder)
        if name.lower().endswith(".glb")
    ]

    files.sort(key=str.lower)

    return files


class JOHAN_OT_import_right_equipment(bpy.types.Operator):
    bl_idname = "johan.import_right_equipment"
    bl_label = "Import Right Equipment"
    bl_description = "Import a GLB from Equipment and place RIGHT_ROOT near the right hand"

    filepath: bpy.props.StringProperty(
        subtype='FILE_PATH'
    )

    filter_glob: bpy.props.StringProperty(
        default=defaults.EQUIPMENT_FILE_FILTER,
        options={'HIDDEN'}
    )

    def invoke(self, context, event):
        folder = paths.get_equipment_folder()

        if folder and os.path.isdir(folder):
            self.filepath = folder + os.sep

        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            target = get_armature()
            hand_name = rig.get_right_hand_name(target)

            root = import_equipment(
                self.filepath,
                RIGHT_ROOT_NAME,
                hand_name
            )

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Imported '{os.path.basename(self.filepath)}' as {root.name}."
        )

        return {'FINISHED'}


class JOHAN_OT_import_left_equipment(bpy.types.Operator):
    bl_idname = "johan.import_left_equipment"
    bl_label = "Import Left Equipment"
    bl_description = "Import a GLB from Equipment and place LEFT_ROOT near the left hand"

    filepath: bpy.props.StringProperty(
        subtype='FILE_PATH'
    )

    filter_glob: bpy.props.StringProperty(
        default=defaults.EQUIPMENT_FILE_FILTER,
        options={'HIDDEN'}
    )

    def invoke(self, context, event):
        folder = paths.get_equipment_folder()

        if folder and os.path.isdir(folder):
            self.filepath = folder + os.sep

        context.window_manager.fileselect_add(self)
        return {'RUNNING_MODAL'}

    def execute(self, context):
        try:
            target = get_armature()
            hand_name = rig.get_left_hand_name(target)

            root = import_equipment(
                self.filepath,
                LEFT_ROOT_NAME,
                hand_name
            )

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Imported '{os.path.basename(self.filepath)}' as {root.name}."
        )

        return {'FINISHED'}


class JOHAN_OT_record_attach_right_equipment(bpy.types.Operator):
    bl_idname = "johan.record_attach_right_equipment"
    bl_label = "Record & Attach Right Equipment"
    bl_description = "Record RIGHT_ROOT placement and attach it to the right hand"

    def execute(self, context):
        try:
            target = get_armature()
            hand_name = rig.get_right_hand_name(target)

            record_and_attach(
                RIGHT_ROOT_NAME,
                hand_name
            )

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"RIGHT_ROOT attached to {hand_name}."
        )

        return {'FINISHED'}


class JOHAN_OT_detach_right_equipment(bpy.types.Operator):
    bl_idname = "johan.detach_right_equipment"
    bl_label = "Detach Right Equipment"
    bl_description = "Detach RIGHT_ROOT while preserving its current world transform"

    def execute(self, context):
        if not detach_equipment(
            RIGHT_ROOT_NAME
        ):
            self.report(
                {'WARNING'},
                "RIGHT_ROOT does not exist."
            )

            return {'CANCELLED'}

        self.report(
            {'INFO'},
            "RIGHT_ROOT detached."
        )

        return {'FINISHED'}


class JOHAN_OT_record_attach_left_equipment(bpy.types.Operator):
    bl_idname = "johan.record_attach_left_equipment"
    bl_label = "Record & Attach Left Equipment"
    bl_description = "Record LEFT_ROOT placement and attach it to the left hand"

    def execute(self, context):
        try:
            target = get_armature()
            hand_name = rig.get_left_hand_name(target)

            record_and_attach(
                LEFT_ROOT_NAME,
                hand_name
            )

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"LEFT_ROOT attached to {hand_name}."
        )

        return {'FINISHED'}


class JOHAN_OT_detach_left_equipment(bpy.types.Operator):
    bl_idname = "johan.detach_left_equipment"
    bl_label = "Detach Left Equipment"
    bl_description = "Detach LEFT_ROOT while preserving its current world transform"

    def execute(self, context):
        if not detach_equipment(
            LEFT_ROOT_NAME
        ):
            self.report(
                {'WARNING'},
                "LEFT_ROOT does not exist."
            )

            return {'CANCELLED'}

        self.report(
            {'INFO'},
            "LEFT_ROOT detached."
        )

        return {'FINISHED'}


class JOHAN_OT_attach_all_equipment(bpy.types.Operator):
    bl_idname = "johan.attach_all_equipment"
    bl_label = "Attach All Equipment"

    def execute(self, context):
        try:
            target = get_armature()
            attached = 0

            if bpy.data.objects.get(
                RIGHT_ROOT_NAME
            ):
                attach_equipment(
                    RIGHT_ROOT_NAME,
                    rig.get_right_hand_name(
                        target
                    )
                )

                attached += 1

            if bpy.data.objects.get(
                LEFT_ROOT_NAME
            ):
                attach_equipment(
                    LEFT_ROOT_NAME,
                    rig.get_left_hand_name(
                        target
                    )
                )

                attached += 1

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        if attached == 0:
            self.report(
                {'WARNING'},
                "No RIGHT_ROOT or LEFT_ROOT found."
            )

            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Attached {attached} equipment root(s)."
        )

        return {'FINISHED'}


class JOHAN_OT_detach_all_equipment(bpy.types.Operator):
    bl_idname = "johan.detach_all_equipment"
    bl_label = "Detach All Equipment"

    def execute(self, context):
        detached = 0

        if detach_equipment(
            RIGHT_ROOT_NAME
        ):
            detached += 1

        if detach_equipment(
            LEFT_ROOT_NAME
        ):
            detached += 1

        if detached == 0:
            self.report(
                {'WARNING'},
                "No RIGHT_ROOT or LEFT_ROOT found."
            )

            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Detached {detached} equipment root(s)."
        )

        return {'FINISHED'}


classes = (
    JOHAN_OT_import_right_equipment,
    JOHAN_OT_import_left_equipment,

    JOHAN_OT_record_attach_right_equipment,
    JOHAN_OT_detach_right_equipment,

    JOHAN_OT_record_attach_left_equipment,
    JOHAN_OT_detach_left_equipment,

    JOHAN_OT_attach_all_equipment,
    JOHAN_OT_detach_all_equipment,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
