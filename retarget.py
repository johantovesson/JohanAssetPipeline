import bpy

from . import rig


MIXAMO_HIPS = "mixamorig:Hips"


def find_reference_source(target):
    if not hasattr(target, "retargeting_context"):
        raise RuntimeError(
            "Blender Animation Retargeting is not available on this character."
        )

    ctx = target.retargeting_context

    if ctx.source and ctx.source.name in bpy.data.objects:
        return ctx.source

    for obj in bpy.data.objects:
        if obj == target:
            continue

        if obj.type != 'ARMATURE':
            continue

        if obj.data.bones.get(MIXAMO_HIPS):
            return obj

    raise RuntimeError("Could not find the permanent Mixamo reference armature.")


def restore_retarget_setup():
    target = rig.get_target()
    rig.make_active(target)

    rig_type = rig.get_rig_type(target)

    #
    # A character already using the Mixamo skeleton requires no retargeting.
    #
    if rig_type == rig.RIG_MIXAMO:
        return target, None

    if rig_type != rig.RIG_SORCERESS:
        raise RuntimeError("Unsupported character skeleton.")

    if not hasattr(target, "retargeting_context"):
        raise RuntimeError(
            "Sorceress rig has no Blender Animation Retargeting context."
        )

    ctx = target.retargeting_context

    if len(ctx.mappings) == 0:
        raise RuntimeError(
            "Sorceress rig has no saved retarget bone mappings."
        )

    source = find_reference_source(target)

    ctx.selected_source = source
    ctx.setting_disable_drivers = False
    ctx.update_drivers()

    bpy.context.view_layer.update()

    return target, source


class JOHAN_OT_restore_retarget_setup(bpy.types.Operator):
    bl_idname = "johan.restore_retarget_setup"
    bl_label = "Restore Retarget Setup"
    bl_description = "Restore the Sorceress-to-Mixamo retarget setup when required"

    def execute(self, context):
        try:
            target, source = restore_retarget_setup()

        except Exception as e:
            self.report({'ERROR'}, str(e))
            return {'CANCELLED'}

        if rig.get_rig_type(target) == rig.RIG_MIXAMO:
            self.report({'INFO'}, "Mixamo skeleton detected. Retargeting is not required.")
        else:
            self.report({'INFO'}, f"Retarget restored: {source.name} -> {target.name}")

        return {'FINISHED'}


classes = (
    JOHAN_OT_restore_retarget_setup,
)


def register():
    for cls in classes:
        bpy.utils.register_class(cls)


def unregister():
    for cls in reversed(classes):
        bpy.utils.unregister_class(cls)