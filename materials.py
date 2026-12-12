import bpy
import os

from . import paths
from . import rig


def get_target_mesh(target_armature):
    candidates = []

    #
    # Preferred method:
    # Find meshes using RiggedMesh through an Armature modifier.
    #
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue

        for modifier in obj.modifiers:
            if modifier.type == 'ARMATURE' and modifier.object == target_armature:
                candidates.append(obj)
                break

    #
    # Fallback:
    # Meshes underneath RiggedMesh in the object hierarchy.
    #
    if not candidates:
        for obj in target_armature.children_recursive:
            if obj.type == 'MESH':
                candidates.append(obj)

    if not candidates:
        raise RuntimeError(
            "Could not find a character mesh using the RiggedMesh armature."
        )

    #
    # Character body should normally be the largest mesh.
    #
    candidates.sort(
        key=lambda obj: len(obj.data.vertices),
        reverse=True
    )

    return candidates[0]


def get_donor_mesh(imported_objects):
    meshes = [
        obj
        for obj in imported_objects
        if obj.type == 'MESH'
    ]

    if not meshes:
        raise RuntimeError(
            "The Sorceress source GLB contains no mesh objects."
        )

    #
    # The main character mesh should be the largest imported mesh.
    #
    meshes.sort(
        key=lambda obj: len(obj.data.vertices),
        reverse=True
    )

    return meshes[0]


def print_mesh_info(label, obj):
    mesh = obj.data

    print(
        f"{label}: '{obj.name}' "
        f"vertices={len(mesh.vertices)} "
        f"polygons={len(mesh.polygons)} "
        f"loops={len(mesh.loops)} "
        f"materials={len(mesh.materials)} "
        f"uv_layers={len(mesh.uv_layers)}"
    )


def copy_materials(donor, target):
    donor_mesh = donor.data
    target_mesh = target.data

    if len(donor_mesh.materials) == 0:
        raise RuntimeError(
            "The Sorceress donor mesh contains no materials."
        )

    target_mesh.materials.clear()

    for material in donor_mesh.materials:
        target_mesh.materials.append(material)

    #
    # If polygon topology still matches, restore material-slot assignment too.
    #
    if len(donor_mesh.polygons) == len(target_mesh.polygons):
        for donor_poly, target_poly in zip(
            donor_mesh.polygons,
            target_mesh.polygons
        ):
            target_poly.material_index = donor_poly.material_index

        material_indices_copied = True

    else:
        #
        # This is still perfectly fine for the common Sorceress case where
        # the character uses a single atlas material.
        #
        material_indices_copied = False

        if len(donor_mesh.materials) > 1:
            raise RuntimeError(
                "Donor and target polygon counts differ and the donor uses "
                "multiple materials. Cannot safely restore material indices."
            )

        for poly in target_mesh.polygons:
            poly.material_index = 0

    return material_indices_copied


def copy_uvs_if_missing(donor, target):
    donor_mesh = donor.data
    target_mesh = target.data

    #
    # Mixamo/FBX should normally preserve the Sorceress UVs.
    #
    if len(target_mesh.uv_layers) > 0:
        return False

    if len(donor_mesh.uv_layers) == 0:
        raise RuntimeError(
            "Target has no UV map and donor also contains no UV map."
        )

    if len(donor_mesh.loops) != len(target_mesh.loops):
        raise RuntimeError(
            "Target has no UV map, but donor and target loop counts differ. "
            "Cannot safely copy UV coordinates."
        )

    donor_uv = donor_mesh.uv_layers.active

    if not donor_uv:
        donor_uv = donor_mesh.uv_layers[0]

    target_uv = target_mesh.uv_layers.new(
        name=donor_uv.name
    )

    for i in range(len(donor_mesh.loops)):
        target_uv.data[i].uv = donor_uv.data[i].uv

    return True


def remove_imported_objects(imported_objects):
    for obj in imported_objects:
        if obj.name in bpy.data.objects:
            bpy.data.objects.remove(
                obj,
                do_unlink=True
            )


def restore_source_materials():
    source_path = paths.get_source_model_path()

    if not source_path:
        raise RuntimeError(
            "Could not determine the Sorceress source model path."
        )

    if not os.path.isfile(source_path):
        raise RuntimeError(
            f"Source model not found:\n{source_path}"
        )

    target_armature = rig.get_target()
    target_mesh = get_target_mesh(target_armature)

    print()
    print("========================================")
    print("RESTORE SORCERESS MATERIALS")
    print("========================================")
    print("Source:", source_path)

    objects_before = set(bpy.data.objects)

    bpy.ops.import_scene.gltf(
        filepath=source_path
    )

    imported_objects = [
        obj
        for obj in bpy.data.objects
        if obj not in objects_before
    ]

    if not imported_objects:
        raise RuntimeError(
            "Importing the Sorceress source GLB produced no objects."
        )

    try:
        donor_mesh = get_donor_mesh(
            imported_objects
        )

        print_mesh_info(
            "Target",
            target_mesh
        )

        print_mesh_info(
            "Donor ",
            donor_mesh
        )

        #
        # Vertex count is our most useful topology sanity check.
        #
        if len(donor_mesh.data.vertices) != len(target_mesh.data.vertices):
            raise RuntimeError(
                "Sorceress donor and Mixamo target have different vertex counts.\n"
                f"Donor: {len(donor_mesh.data.vertices)}\n"
                f"Target: {len(target_mesh.data.vertices)}\n\n"
                "The mesh appears to have changed during FBX/Mixamo processing."
            )

        material_indices_copied = copy_materials(
            donor_mesh,
            target_mesh
        )

        uv_copied = copy_uvs_if_missing(
            donor_mesh,
            target_mesh
        )

        #
        # Give Blender a chance to update material/texture display before
        # temporary donor objects disappear.
        #
        bpy.context.view_layer.update()

        material_count = len(
            target_mesh.data.materials
        )

        print()
        print(
            f"Restored {material_count} material(s) "
            f"onto '{target_mesh.name}'."
        )

        if material_indices_copied:
            print("Material polygon assignments restored.")

        if uv_copied:
            print("UV map restored from Sorceress source.")
        else:
            print("Existing target UV map preserved.")

    finally:
        #
        # Remove only the temporary donor scene objects.
        #
        # The copied material datablocks remain because target_mesh now uses
        # them, and their image textures therefore remain referenced too.
        #
        remove_imported_objects(
            imported_objects
        )

    bpy.context.view_layer.update()

    print("Temporary Sorceress donor objects removed.")
    print("========================================")

    return target_mesh


class JOHAN_OT_restore_source_materials(bpy.types.Operator):
    bl_idname = "johan.restore_source_materials"
    bl_label = "Restore Sorceress Materials"
    bl_description = (
        "Import the matching SourceModels GLB temporarily and restore its "
        "materials/textures onto the current character mesh"
    )

    def execute(self, context):
        try:
            target_mesh = restore_source_materials()

        except Exception as e:
            print()
            print("MATERIAL RESTORE FAILED")
            print(str(e))

            self.report(
                {'ERROR'},
                str(e)
            )

            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Restored Sorceress materials to '{target_mesh.name}'."
        )

        return {'FINISHED'}


classes = (
    JOHAN_OT_restore_source_materials,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)