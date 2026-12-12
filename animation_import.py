"""Copy animation recipes, never another character's baked rig/actions."""

import os

import bpy
from bpy_extras.io_utils import ImportHelper

from . import animation_sets, animations, paths


def snapshot_mapping(mapping):
    values = {}
    for prop in mapping.bl_rna.properties:
        name = prop.identifier
        if prop.is_readonly or name in {'rna_type', 'name', 'action_name', 'display_name'}:
            continue
        value = getattr(mapping, name)
        if prop.type == 'POINTER':
            if value is not None and not isinstance(
                value,
                (bpy.types.Material, bpy.types.Action)
            ):
                raise RuntimeError(f"Unsupported animation setting: {name}")
        elif prop.type not in {'BOOLEAN', 'INT', 'FLOAT', 'STRING', 'ENUM'}:
            raise RuntimeError(f"Unsupported animation setting: {name}")
        elif getattr(prop, 'is_array', False):
            value = tuple(value)
        values[name] = value
    return values


def material_dependencies(materials, user_map):
    dependencies = {}
    for dependency, users in user_map.items():
        for user in users:
            dependencies.setdefault(user, set()).add(dependency)
    retained = set()
    pending = list(materials)
    while pending:
        block = pending.pop()
        if block in retained:
            continue
        if isinstance(block, (bpy.types.Object, bpy.types.Collection, bpy.types.Scene)):
            raise RuntimeError(
                "A custom effect material references scene objects. "
                "Remove those references in the source material before importing."
            )
        retained.add(block)
        pending.extend(dependencies.get(block, ()))
    return retained


def import_character_animation_settings(scene, filepath, source_scene_name=""):
    if not bpy.data.filepath:
        raise RuntimeError("Save the current character .blend before importing settings.")
    filepath = os.path.abspath(bpy.path.abspath(filepath))
    if not filepath.lower().endswith('.blend') or not os.path.isfile(filepath):
        raise RuntimeError("Choose an existing character .blend file.")
    if os.path.samefile(filepath, bpy.data.filepath):
        raise RuntimeError("Choose a different character .blend file.")

    before = set(bpy.data.user_map())
    imported = set()
    retained = set()
    backups = {}
    added_names = []
    previous_suspension = animation_sets._suspend_release_preview
    animation_sets._suspend_release_preview = True
    try:
        # Appending scenes exposes registered PropertyGroups and material pointers.
        # Nothing is linked into the current scene; all unrelated IDs are removed.
        with bpy.data.libraries.load(filepath, link=False) as (source, destination):
            names = list(source.scenes)
            if source_scene_name and source_scene_name not in names:
                raise RuntimeError(f"Scene '{source_scene_name}' not found. Available: {', '.join(names)}")
            destination.scenes = [source_scene_name] if source_scene_name else list(names)
        imported = set(bpy.data.user_map()) - before
        candidates = []
        for name, source_scene in zip([source_scene_name] if source_scene_name else names, destination.scenes):
            selected = [
                item
                for item in source_scene.johan_animation_mappings
                if item.enabled and animation_sets.mapping_has_source(item)
            ]
            if selected:
                candidates.append((name, selected))
        if not candidates:
            raise RuntimeError("The saved file has no enabled animation slots with a source clip assigned.")
        if len(candidates) != 1:
            raise RuntimeError("Several scenes have animation settings. Enter Scene Name in the file browser: " + ', '.join(name for name, _ in candidates))

        recipes = {}
        source_root = os.path.join(os.path.dirname(filepath), 'Animations')
        destination_root = paths.get_animations_folder()
        valid_actions = dict(animation_sets.GAME_ACTIONS)
        local_sources = set()
        for item in candidates[0][1]:
            name = item.action_name
            if name not in valid_actions or name in recipes:
                raise RuntimeError(f"Unknown or duplicate animation slot: {name}")
            values = snapshot_mapping(item)

            if values.get('source_kind') == 'ACTION':
                source_action = values.get('source_action')

                if source_action is None:
                    raise RuntimeError(
                        f"{name}: embedded source Action is missing. "
                        "No settings were imported."
                    )

                source_action.use_fake_user = True
                local_sources.add(source_action)
                values['source_path'] = ""
            else:
                clip = values['source_path']
                if clip.startswith('//'):
                    clip = bpy.path.abspath(clip, start=os.path.dirname(filepath))
                else:
                    clip = os.path.normpath(os.path.join(source_root, clip))
                if not os.path.isfile(clip):
                    raise RuntimeError(f"{name}: source animation is missing:\n{clip}\nNo settings were imported.")
                try:
                    values['source_path'] = os.path.relpath(clip, destination_root)
                except ValueError:  # Different drives: keep an absolute source path.
                    values['source_path'] = clip
            recipes[name] = values

        materials = {value for values in recipes.values() for value in values.values() if isinstance(value, bpy.types.Material)}
        keep = material_dependencies(materials, bpy.data.user_map()) & imported
        keep |= local_sources & imported
        for name, values in recipes.items():
            mapping = animation_sets.get_mapping(scene, name)
            if mapping is None:
                mapping = scene.johan_animation_mappings.add()
                mapping.action_name = name
                mapping.display_name = valid_actions[name]
                added_names.append(name)
            else:
                backups[name] = snapshot_mapping(mapping)
            for key, value in values.items():
                setattr(mapping, key, value)
        retained = keep
        return list(recipes)
    except Exception:
        for name, values in backups.items():
            mapping = animation_sets.get_mapping(scene, name)
            for key, value in values.items():
                setattr(mapping, key, value)
        for index in reversed(range(len(scene.johan_animation_mappings))):
            if scene.johan_animation_mappings[index].action_name in added_names:
                scene.johan_animation_mappings.remove(index)
        raise
    finally:
        # Also handle a partial library-load failure, without touching preexisting IDs.
        try:
            imported |= set(bpy.data.user_map()) - before
            bpy.data.batch_remove(ids=imported - retained)
        finally:
            animation_sets._suspend_release_preview = previous_suspension


class JOHAN_OT_import_character_animations(bpy.types.Operator, ImportHelper):
    bl_idname = 'johan.import_character_animations'
    bl_label = 'Import From Character'
    bl_description = 'Copy enabled animation slots, speed, playback, trails and effects from another saved character; replace matching slots only'
    bl_options = {'REGISTER', 'UNDO'}
    filename_ext = '.blend'

    filter_glob: bpy.props.StringProperty(default='*.blend', options={'HIDDEN'})
    source_scene_name: bpy.props.StringProperty(name='Scene Name', description='Leave empty for files with one configured scene')
    build_after_import: bpy.props.BoolProperty(name='Build Imported Animations', default=True, description='Build the imported source clips for the current character rig')

    def invoke(self, context, event):
        self.filepath = os.path.dirname(bpy.data.filepath) + os.sep if bpy.data.filepath else ''
        return ImportHelper.invoke(self, context, event)

    def draw(self, context):
        self.layout.label(text='Replaces matching enabled source slots.')
        self.layout.label(text='Other current slots stay unchanged.')
        self.layout.prop(self, 'build_after_import')
        self.layout.prop(self, 'source_scene_name')

    def execute(self, context):
        try:
            names = import_character_animation_settings(context.scene, self.filepath, self.source_scene_name.strip())
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        failures = []
        if self.build_after_import:
            for name in names:
                try:
                    animations.build_single_mapped_animation(context.scene, name, force=False)
                except Exception as error:
                    failures.append(name)
                    print(f"Johan animation import: {name} build failed: {error}")
        animation_sets.update_release_preview(None, context)
        if failures:
            self.report({'WARNING'}, f"Settings imported. Build failed for: {', '.join(failures)}. See console; fix the setup and use Build Changed.")
        else:
            suffix = ' and built' if self.build_after_import else '; use Build Changed when ready'
            self.report({'INFO'}, f"Imported {len(names)} animation slots{suffix}.")
        return {'FINISHED'}


def register():
    bpy.utils.register_class(JOHAN_OT_import_character_animations)


def unregister():
    bpy.utils.unregister_class(JOHAN_OT_import_character_animations)
