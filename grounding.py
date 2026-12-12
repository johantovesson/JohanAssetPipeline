import bpy

from mathutils import Vector

from . import rig


GROUND_EPSILON = 0.00001


def get_skinned_meshes(armature):
    meshes = []

    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue

        for modifier in obj.modifiers:
            if modifier.type == 'ARMATURE' and modifier.object == armature:
                meshes.append(obj)
                break

    if not meshes:
        for obj in armature.children_recursive:
            if obj.type == 'MESH':
                meshes.append(obj)

    if not meshes:
        raise RuntimeError(
            "Could not find any meshes skinned to RiggedMesh."
        )

    return meshes


def get_character_objects(armature, meshes):
    objects = {armature}

    for mesh in meshes:
        objects.add(mesh)

        parent = mesh.parent

        while parent:
            objects.add(parent)

            if parent == armature:
                break

            parent = parent.parent

    return objects


def get_movable_roots(objects):
    roots = []

    for obj in objects:
        if obj.parent not in objects:
            roots.append(obj)

    return roots


def get_lowest_world_z(meshes):
    depsgraph = bpy.context.evaluated_depsgraph_get()

    minimum_z = None

    for obj in meshes:
        evaluated = obj.evaluated_get(depsgraph)
        evaluated_mesh = evaluated.to_mesh()

        try:
            world = evaluated.matrix_world

            for vertex in evaluated_mesh.vertices:
                world_position = world @ vertex.co
                z = world_position.z

                if minimum_z is None or z < minimum_z:
                    minimum_z = z

        finally:
            evaluated.to_mesh_clear()

    if minimum_z is None:
        raise RuntimeError(
            "Could not determine the character's lowest vertex."
        )

    return minimum_z


def move_character_roots(roots, delta_z):
    for obj in roots:
        matrix = obj.matrix_world.copy()
        translation = matrix.translation.copy()

        translation.z += delta_z
        matrix.translation = translation

        obj.matrix_world = matrix

    bpy.context.view_layer.update()


def ground_character():
    armature = rig.get_target()

    if not rig.uses_direct_humanoid_actions(armature):
        raise RuntimeError(
            "Ground Character supports Mixamo and Meshy characters."
        )

    meshes = get_skinned_meshes(armature)
    character_objects = get_character_objects(
        armature,
        meshes
    )
    roots = get_movable_roots(
        character_objects
    )

    old_pose_position = armature.data.pose_position

    try:
        #
        # Measure the undeformed character rather than whichever animation
        # happens to be active.
        #
        armature.data.pose_position = 'REST'
        bpy.context.view_layer.update()

        minimum_z = get_lowest_world_z(
            meshes
        )

        print()
        print("========================================")
        print("GROUND CHARACTER")
        print("========================================")
        print(f"Lowest vertex before: {minimum_z:.6f}")
        print(
            "Moving roots:",
            ", ".join(obj.name for obj in roots)
        )

        if abs(minimum_z) > GROUND_EPSILON:
            move_character_roots(
                roots,
                -minimum_z
            )

        bpy.context.view_layer.update()

        final_z = get_lowest_world_z(
            meshes
        )

        print(f"Lowest vertex after:  {final_z:.6f}")
        print("========================================")

        return minimum_z, final_z

    finally:
        armature.data.pose_position = old_pose_position
        bpy.context.view_layer.update()


class JOHAN_OT_ground_character(bpy.types.Operator):
    bl_idname = "johan.ground_character"
    bl_label = "Ground Character"
    bl_description = "Move the complete humanoid character so its lowest mesh vertex is at Z=0"

    def execute(self, context):
        try:
            before, after = ground_character()

        except Exception as e:
            print()
            print("GROUND CHARACTER FAILED")
            print(str(e))

            self.report(
                {'ERROR'},
                str(e)
            )

            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Character grounded: {before:.4f} -> {after:.4f}"
        )

        return {'FINISHED'}


classes = (
    JOHAN_OT_ground_character,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)
