import bpy
import os


def get_workfolder():
    if not bpy.data.filepath:
        return None

    return os.path.dirname(bpy.data.filepath)


def get_character_name():
    if not bpy.data.filepath:
        return None

    name = os.path.splitext(os.path.basename(bpy.data.filepath))[0]

    if name.endswith("_Master"):
        name = name[:-7]

    return name


def get_animations_folder():
    workfolder = get_workfolder()

    if not workfolder:
        return None

    return os.path.join(workfolder, "Animations")


def get_active_animations_folder():
    workfolder = get_workfolder()

    if not workfolder:
        return None

    return os.path.join(workfolder, "Animations", "Active")


def get_equipment_folder():
    workfolder = get_workfolder()

    if not workfolder:
        return None

    return os.path.join(workfolder, "Equipment")


def get_source_models_folder():
    workfolder = get_workfolder()

    if not workfolder:
        return None

    return os.path.join(workfolder, "SourceModels")


def get_source_model_path():
    folder = get_source_models_folder()
    character_name = get_character_name()

    if not folder or not character_name:
        return None

    return os.path.join(folder, character_name + ".glb")


def get_output_folder():
    workfolder = get_workfolder()

    if not workfolder:
        return None

    return os.path.join(workfolder, "Output")


def get_output_glb_path():
    if not bpy.data.filepath:
        return None

    output_folder = get_output_folder()
    filename = os.path.splitext(os.path.basename(bpy.data.filepath))[0] + ".glb"

    return os.path.join(output_folder, filename)


def register():
    pass


def unregister():
    pass