"""Attack markers are authored on the Blender timeline; combat owns gameplay time."""
import json
import math
import os
import tempfile

import bpy

from . import paths

ATTACK_ACTIONS = {'Attack1', 'Attack2', 'Attack3', 'Cast', 'Special'}


def source_defaults_path(mapping):
    root = paths.get_animations_folder()
    if not root or not mapping.source_path:
        return None
    return os.path.normpath(os.path.join(root, mapping.source_path)) + '.johan.json'


def load_source_default(mapping):
    mapping.attack_event_frame = -1
    filename = source_defaults_path(mapping)
    if not filename or not os.path.isfile(filename):
        return
    with open(filename, encoding='utf-8') as stream:
        values = json.load(stream)
    frame = values.get('attack_event_frame', -1)
    if values.get('version') != 1 or not isinstance(frame, int) or isinstance(frame, bool) or frame < -1:
        raise RuntimeError(f'Invalid animation defaults: {filename}')
    mapping.attack_event_frame = frame


def on_source_changed(mapping, context):
    try:
        load_source_default(mapping)
    except (ValueError, OSError, RuntimeError) as error:
        print(f'Johan attack metadata: {error}')


def event_progress(frame, first_frame, frame_step, frame_count):
    if frame < 0:
        return -1.0
    # One exported cell lasts frame_step source frames, including the last cell.
    progress = (frame - first_frame) / float(frame_step * frame_count)
    if not math.isfinite(progress) or not 0.0 <= progress < 1.0:
        raise RuntimeError('Attack Event Frame is outside the exported animation.')
    return progress


def save_source_default(mapping):
    filename = source_defaults_path(mapping)
    if not filename or not os.path.isfile(filename[:-len('.johan.json')]):
        raise RuntimeError('Choose an existing source animation first.')
    if mapping.attack_event_frame < 0:
        raise RuntimeError('Set Attack Event Frame before saving a default.')
    values = {'version': 1}
    if os.path.isfile(filename):
        with open(filename, encoding='utf-8') as stream:
            values = json.load(stream)
        if values.get('version') != 1:
            raise RuntimeError('Unsupported animation-defaults version.')
    values['attack_event_frame'] = mapping.attack_event_frame
    handle, temporary = tempfile.mkstemp(prefix='.johan-default-', suffix='.tmp', dir=os.path.dirname(filename))
    try:
        with os.fdopen(handle, 'w', encoding='utf-8') as stream:
            json.dump(values, stream, indent=2)
            stream.write('\n')
        os.replace(temporary, filename)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class JOHAN_OT_attack_marker(bpy.types.Operator):
    bl_idname = 'johan.attack_marker'
    bl_label = 'Attack Event'
    bl_options = {'REGISTER', 'UNDO'}
    action_name: bpy.props.StringProperty()
    operation: bpy.props.EnumProperty(items=(('CURRENT', 'Use Current Frame', ''), ('SAVE', 'Save As Source Default', ''), ('LOAD', 'Load Source Default', '')))

    def execute(self, context):
        from . import animation_sets, rig
        mapping = animation_sets.get_mapping(context.scene, self.action_name)
        try:
            if not mapping or not animation_sets.mapping_has_source(mapping):
                raise RuntimeError('Choose a source animation first.')
            if self.operation == 'CURRENT':
                target = rig.get_target()
                action = target.animation_data.action if target and target.animation_data else None
                if not action or action.name != self.action_name:
                    raise RuntimeError(f'Preview {self.action_name} before capturing its event frame.')
                frame = context.scene.frame_current
                if not action.frame_range[0] <= frame <= action.frame_range[1]:
                    raise RuntimeError('Current frame is outside the animation.')
                mapping.attack_event_frame = frame
            elif self.operation == 'SAVE':
                save_source_default(mapping)
            else:
                load_source_default(mapping)
        except (ValueError, OSError, RuntimeError) as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}
        self.report({'INFO'}, f'{self.action_name}: attack event frame {mapping.attack_event_frame}')
        return {'FINISHED'}


def draw(layout, mapping):
    row = layout.row(align=True)
    row.prop(mapping, 'attack_event_frame', text='Attack Event Frame')
    button = row.operator('johan.attack_marker', text='Use Current Frame')
    button.action_name, button.operation = mapping.action_name, 'CURRENT'

    if mapping.source_kind == 'FILE' and mapping.source_path:
        row = layout.row(align=True)
        for operation, label in (
            ('SAVE', 'Save As Source Default'),
            ('LOAD', 'Load Default')
        ):
            button = row.operator('johan.attack_marker', text=label)
            button.action_name, button.operation = mapping.action_name, operation
    else:
        layout.label(
            text="Attack event is stored in this .blend file",
            icon='FILE_BLEND'
        )

    if mapping.attack_event_frame < 0:
        layout.label(text='Attack event not configured.', icon='ERROR')


def register():
    bpy.utils.register_class(JOHAN_OT_attack_marker)


def unregister():
    bpy.utils.unregister_class(JOHAN_OT_attack_marker)
