import bpy
import csv
import math
import os
import shutil
import tempfile

from array import array

from mathutils import Vector

from . import animation_sets
from . import attack_metadata
from . import defaults
from . import equipment
from . import paths
from . import release_effects
from . import rig
from . import trails


DIRECTION_NAMES = (
    "E",
    "SE",
    "S",
    "SW",
    "W",
    "NW",
    "N",
    "NE",
)


DIRECTION_ANGLES = (
     90.0,     # E
     45.0,     # SE
      0.0,     # S
    -45.0,     # SW
    -90.0,     # W
   -135.0,     # NW
    180.0,     # N
    135.0,     # NE
)


TEMP_COLLECTION_NAME = "__JOHAN_SPRITE_SNAPSHOTS"
_sprite_output_folder_override = None
_unit_icon_output_path_override = None


def get_render_settings(scene):
    return scene.johan_sprite_settings


def lerp(a, b, t):
    return a + (b - a) * t


def get_character_meshes(armature):
    meshes = []

    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue

        parent = obj.parent

        while parent:
            if parent == armature:
                meshes.append(obj)
                break

            parent = parent.parent

    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue

        if obj in meshes:
            continue

        for modifier in obj.modifiers:
            if (
                modifier.type == 'ARMATURE'
                and modifier.object == armature
            ):
                meshes.append(obj)
                break

    if not meshes:
        raise RuntimeError(
            "Could not find character/equipment meshes."
        )

    return meshes


def is_under_equipment_root(obj):
    parent = obj.parent

    while parent:
        if parent.name in (
            "RIGHT_ROOT",
            "LEFT_ROOT"
        ):
            return True

        parent = parent.parent

    return False


def has_armature_modifier(obj, armature):
    for modifier in obj.modifiers:
        if (
            modifier.type == 'ARMATURE'
            and modifier.object == armature
        ):
            return True

    return False


def get_character_body_meshes(armature):
    meshes = []

    #
    # Preferred:
    #
    # Any mesh actually deformed by the character armature is considered
    # part of the character body. Equipment parented below RIGHT_ROOT /
    # LEFT_ROOT is explicitly excluded.
    #
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue

        if obj.name.startswith(
            "__JOHAN_"
        ):
            continue

        if is_under_equipment_root(
            obj
        ):
            continue

        if has_armature_modifier(
            obj,
            armature
        ):
            meshes.append(
                obj
            )

    if meshes:
        return meshes

    #
    # Fallback for unusual character files where meshes are descendants
    # of the armature but do not have the Armature modifier directly.
    #
    for obj in bpy.data.objects:
        if obj.type != 'MESH':
            continue

        if obj.name.startswith(
            "__JOHAN_"
        ):
            continue

        if is_under_equipment_root(
            obj
        ):
            continue

        parent = obj.parent

        while parent:
            if parent == armature:
                meshes.append(
                    obj
                )
                break

            parent = parent.parent

    if not meshes:
        raise RuntimeError(
            "Could not find character body meshes for canonical sprite framing."
        )

    return meshes


def get_evaluated_world_bounds(objects):
    points = get_evaluated_world_points(objects)
    minimum = Vector((
        min(point.x for point in points),
        min(point.y for point in points),
        min(point.z for point in points),
    ))
    maximum = Vector((
        max(point.x for point in points),
        max(point.y for point in points),
        max(point.z for point in points),
    ))
    return minimum, maximum


def get_evaluated_world_points(objects):
    depsgraph = (
        bpy.context.evaluated_depsgraph_get()
    )
    points = []

    for obj in objects:
        if obj.type != 'MESH':
            continue

        evaluated = obj.evaluated_get(
            depsgraph
        )

        mesh = evaluated.to_mesh()

        try:
            for vertex in mesh.vertices:
                p = (
                    evaluated.matrix_world
                    @ vertex.co
                )

                points.append(p)

        finally:
            evaluated.to_mesh_clear()

    if not points:
        raise RuntimeError(
            "Could not determine evaluated character body bounds."
        )

    return points


def get_canonical_character_framing(
    armature,
    body_meshes
):
    old_pose_position = (
        armature.data.pose_position
    )

    try:
        #
        # Both scale and camera position are established from exactly one
        # canonical REST-pose measurement.
        #
        # Active Actions, animation poses and hand equipment therefore have
        # no influence on the world-to-pixel scale or camera placement.
        #
        armature.data.pose_position = (
            'REST'
        )

        bpy.context.view_layer.update()

        points = get_evaluated_world_points(body_meshes)
        minimum = Vector((
            min(point.x for point in points),
            min(point.y for point in points),
            min(point.z for point in points),
        ))
        maximum = Vector((
            max(point.x for point in points),
            max(point.y for point in points),
            max(point.z for point in points),
        ))

        character_height = (
            maximum.z
            - minimum.z
        )

        if character_height <= 0.0:
            raise RuntimeError(
                "Invalid canonical character body height."
            )

        center = (
            minimum
            + maximum
        ) * 0.5

        feet = Vector((
            armature.matrix_world.translation.x,
            armature.matrix_world.translation.y,
            minimum.z,
        ))
        return (
            character_height,
            center,
            feet,
            points,
        )

    finally:
        armature.data.pose_position = (
            old_pose_position
        )

        bpy.context.view_layer.update()


def get_world_bounds(objects):
    minimum = Vector((
        float("inf"),
        float("inf"),
        float("inf"),
    ))

    maximum = Vector((
        float("-inf"),
        float("-inf"),
        float("-inf"),
    ))

    found = False

    for obj in objects:
        if obj.type != 'MESH':
            continue

        for corner in obj.bound_box:
            p = (
                obj.matrix_world
                @ Vector(corner)
            )

            minimum.x = min(
                minimum.x,
                p.x
            )

            minimum.y = min(
                minimum.y,
                p.y
            )

            minimum.z = min(
                minimum.z,
                p.z
            )

            maximum.x = max(
                maximum.x,
                p.x
            )

            maximum.y = max(
                maximum.y,
                p.y
            )

            maximum.z = max(
                maximum.z,
                p.z
            )

            found = True

    if not found:
        raise RuntimeError(
            "Could not determine character bounds."
        )

    return (
        minimum,
        maximum
    )


def get_selected_generated_actions():
    selected = (
        animation_sets.get_selected_animation_sources(
            bpy.context.scene
        )
    )

    if not selected:
        raise RuntimeError(
            "No animations are checked in the Animation Library."
        )

    actions = []
    missing = []

    for (
        animation_name,
        source_kind,
        source,
        folder_name
    ) in selected:
        action = bpy.data.actions.get(
            animation_name
        )

        if (
            not action
            or not action.get(
                "johan_generated_animation",
                False
            )
        ):
            missing.append(
                animation_name
            )

            continue

        actions.append(
            action
        )

    if missing:
        raise RuntimeError(
            "The following selected animations have not been built:\n"
            + "\n".join(missing)
            + "\n\nRun Build Selected Animations & Export GLB first."
        )

    return actions


def get_action_frames(
    action,
    frame_step
):
    start = int(
        round(
            action.frame_range[0]
        )
    )

    end = int(
        round(
            action.frame_range[1]
        )
    )

    if end < start:
        raise RuntimeError(
            f"Invalid frame range for '{action.name}'."
        )

    if frame_step < 1:
        raise RuntimeError(
            "Frame Step must be at least 1."
        )

    frames = list(
        range(
            start,
            end + 1,
            frame_step
        )
    )

    if not frames:
        frames.append(
            start
        )

    return frames


def get_action_frame_step(settings, action):
    if action.name.lower() in {'walk', 'run'}:
        return int(settings.locomotion_frame_step)

    return int(settings.frame_step)


def sanitize_filename(name):
    invalid = '<>:"/\\|?*'
    result = name

    for character in invalid:
        result = result.replace(
            character,
            "_"
        )

    return result


def round_up(value, multiple):
    return int(math.ceil(float(value) / float(multiple))) * multiple


def analyze_sprite_alpha(
    filepath, frame_count, cell_width, cell_height,
    alpha_threshold=(1.0 / 255.0), guard_pixels=1
):
    image = bpy.data.images.load(filepath, check_existing=False)

    try:
        width, height = int(image.size[0]), int(image.size[1])
        expected_width = frame_count * cell_width
        expected_height = 8 * cell_height

        if width != expected_width or height != expected_height:
            raise RuntimeError(
                f"Rendered image is {width}x{height}; expected "
                f"{expected_width}x{expected_height}."
            )

        pixels = array('f', [0.0]) * (width * height * 4)
        image.pixels.foreach_get(pixels)
        bounds = [None] * (frame_count * 8)

        for y in range(height):
            row = y // cell_height
            local_y = y % cell_height
            pixel_base = y * width * 4

            for x in range(width):
                if pixels[pixel_base + x * 4 + 3] <= alpha_threshold:
                    continue

                column = x // cell_width
                local_x = x % cell_width
                index = row * frame_count + column
                current = bounds[index]

                if current is None:
                    bounds[index] = [local_x, local_y, local_x, local_y]
                else:
                    current[0] = min(current[0], local_x)
                    current[1] = min(current[1], local_y)
                    current[2] = max(current[2], local_x)
                    current[3] = max(current[3], local_y)

        touch_x = False
        touch_y = False
        blank_cells = []

        for index, bound in enumerate(bounds):
            if bound is None:
                blank_cells.append(index)
                continue

            if (
                bound[0] <= guard_pixels
                or bound[2] >= cell_width - 1 - guard_pixels
            ):
                touch_x = True

            if (
                bound[1] <= guard_pixels
                or bound[3] >= cell_height - 1 - guard_pixels
            ):
                touch_y = True

        return {
            "bounds": bounds,
            "touch_x": touch_x,
            "touch_y": touch_y,
            "blank_cells": blank_cells,
        }

    finally:
        bpy.data.images.remove(image)


def get_unit_icon_path(unit_name, create=True):
    settings = get_render_settings(bpy.context.scene)
    animation_root = bpy.path.abspath(settings.sprite_output_folder.strip())
    icon_folder = os.path.join(os.path.dirname(os.path.normpath(animation_root)), "Icons")
    if create:
        os.makedirs(icon_folder, exist_ok=True)
    return os.path.join(icon_folder, unit_name + ".png")


def export_unit_icon(idle_sheet_path, frame_count, cell_width, cell_height):
    animation_folder = os.path.dirname(idle_sheet_path)
    unit_name = os.path.basename(os.path.normpath(animation_folder))
    icon_path = _unit_icon_output_path_override or get_unit_icon_path(unit_name)
    os.makedirs(os.path.dirname(icon_path), exist_ok=True)
    south_direction_index = DIRECTION_NAMES.index("S")
    source = bpy.data.images.load(idle_sheet_path, check_existing=False)
    icon = None

    try:
        width, height = int(source.size[0]), int(source.size[1])
        expected_width = frame_count * cell_width
        expected_height = len(DIRECTION_NAMES) * cell_height

        if width != expected_width or height != expected_height:
            raise RuntimeError(
                f"Idle sheet is {width}x{height}; expected "
                f"{expected_width}x{expected_height}."
            )

        source_pixels = array('f', [0.0]) * (width * height * 4)
        icon_pixels = array('f', [0.0]) * (cell_width * cell_height * 4)
        source.pixels.foreach_get(source_pixels)
        source_y = (len(DIRECTION_NAMES) - 1 - south_direction_index) * cell_height

        for y in range(cell_height):
            source_start = ((source_y + y) * width) * 4
            source_end = source_start + cell_width * 4
            target_start = y * cell_width * 4
            icon_pixels[target_start:target_start + cell_width * 4] = source_pixels[source_start:source_end]

        icon = bpy.data.images.new(
            "__JOHAN_UNIT_ICON",
            width=cell_width,
            height=cell_height,
            alpha=True,
            float_buffer=False
        )
        icon.pixels.foreach_set(icon_pixels)
        icon.filepath_raw = icon_path
        icon.file_format = 'PNG'
        icon.save()

    finally:
        if icon:
            bpy.data.images.remove(icon)
        bpy.data.images.remove(source)

    return icon_path


def find_unit_atlas_groups(output_root, character_name):
    if not os.path.isdir(output_root):
        return []

    atlas_groups = []

    for atlas_group in os.listdir(output_root):
        group_folder = os.path.join(output_root, atlas_group)
        unit_folder = os.path.join(group_folder, character_name)

        if os.path.isdir(group_folder) and os.path.isdir(unit_folder):
            atlas_groups.append(atlas_group)

    return sorted(atlas_groups, key=str.casefold)


def get_sprite_output_folder(create=True):
    if _sprite_output_folder_override:
        return _sprite_output_folder_override

    settings = get_render_settings(
        bpy.context.scene
    )

    output_root = bpy.path.abspath(
        settings.sprite_output_folder.strip()
    )

    character_name = (
        paths.get_character_name()
    )
    atlas_group = settings.atlas_group.strip()

    if (
        not settings.sprite_output_folder.strip()
        or not atlas_group
        or not character_name
    ):
        raise RuntimeError(
            "Could not determine sprite output folder."
        )

    if atlas_group in {'.', '..'} or any(character in atlas_group for character in '<>:"/\\|?*'):
        raise RuntimeError(
            "Atlas Group must be one valid directory name without path separators."
        )

    folder = os.path.join(
        output_root,
        atlas_group,
        character_name
    )

    existing_atlas_groups = find_unit_atlas_groups(
        output_root,
        character_name
    )
    other_atlas_groups = [
        existing_group
        for existing_group in existing_atlas_groups
        if existing_group.casefold() != atlas_group.casefold()
    ]

    if other_atlas_groups:
        existing_groups = ", ".join(other_atlas_groups)
        raise RuntimeError(
            f"Unit '{character_name}' already exists in atlas group "
            f"'{existing_groups}', but the current Atlas Group is "
            f"'{atlas_group}'. Select the existing atlas group before export."
        )

    if create:
        os.makedirs(
            folder,
            exist_ok=True
        )

    return folder


def create_temp_collection():
    existing = (
        bpy.data.collections.get(
            TEMP_COLLECTION_NAME
        )
    )

    if existing:
        delete_temp_collection(
            existing
        )

    collection = bpy.data.collections.new(
        TEMP_COLLECTION_NAME
    )

    bpy.context.scene.collection.children.link(
        collection
    )

    collection.hide_render = False
    collection.hide_viewport = False

    def find_layer_collection(layer_collection):
        if layer_collection.collection == collection:
            return layer_collection

        for child in layer_collection.children:
            found = find_layer_collection(child)
            if found:
                return found

        return None

    layer_collection = find_layer_collection(
        bpy.context.view_layer.layer_collection
    )

    if layer_collection:
        layer_collection.exclude = False
        layer_collection.hide_viewport = False

    return collection


def delete_temp_collection(collection):
    if not collection:
        return

    for obj in list(
        collection.objects
    ):
        data = obj.data
        object_type = obj.type

        bpy.data.objects.remove(
            obj,
            do_unlink=True
        )

        if (
            data
            and data.name in bpy.data.meshes
            and data.users == 0
        ):
            bpy.data.meshes.remove(
                data
            )

        elif (
            data
            and object_type == 'LIGHT'
            and data.name in bpy.data.lights
            and data.users == 0
        ):
            bpy.data.lights.remove(
                data
            )

    if (
        collection.name
        in bpy.data.collections
    ):
        bpy.data.collections.remove(
            collection
        )


def create_snapshot_meshes(
    source_meshes,
    collection
):
    depsgraph = (
        bpy.context.evaluated_depsgraph_get()
    )

    snapshots = []

    for source_obj in source_meshes:
        evaluated = source_obj.evaluated_get(
            depsgraph
        )

        mesh = bpy.data.meshes.new_from_object(
            evaluated,
            preserve_all_data_layers=True,
            depsgraph=depsgraph
        )

        snapshot = bpy.data.objects.new(
            "__JOHAN_SNAPSHOT",
            mesh
        )

        collection.objects.link(
            snapshot
        )

        snapshot.hide_render = False
        snapshot.hide_viewport = False
        snapshot.hide_set(False)

        if hasattr(snapshot, "visible_camera"):
            snapshot.visible_camera = True

        snapshot.matrix_world = (
            evaluated.matrix_world.copy()
        )

        if (
            len(snapshot.data.materials) == 0
            and len(source_obj.data.materials) > 0
        ):
            for material in source_obj.data.materials:
                snapshot.data.materials.append(
                    material
                )

        snapshots.append(
            snapshot
        )

    polygon_count = sum(len(snapshot.data.polygons) for snapshot in snapshots)

    if not snapshots or polygon_count == 0:
        raise RuntimeError(
            "Evaluated sprite snapshots contain no renderable mesh polygons."
        )

    return snapshots


def translate_snapshots(
    snapshots,
    offset
):
    for obj in snapshots:
        matrix = (
            obj.matrix_world.copy()
        )

        matrix.translation += (
            offset
        )

        obj.matrix_world = (
            matrix
        )


def configure_sheet_render(
    scene,
    frame_count,
    cell_width,
    cell_height
):
    settings = (
        get_render_settings(
            scene
        )
    )

    scene.render.engine = (
        'BLENDER_EEVEE'
    )

    scene.render.resolution_x = (
        cell_width
        * frame_count
    )

    scene.render.resolution_y = (
        cell_height
        * 8
    )

    scene.render.resolution_percentage = (
        100
    )

    scene.render.film_transparent = (
        True
    )

    scene.render.image_settings.file_format = (
        'PNG'
    )

    scene.render.image_settings.color_mode = (
        'RGBA'
    )

    scene.render.image_settings.color_depth = (
        '8'
    )

    scene.render.use_border = (
        False
    )

    scene.render.use_crop_to_border = (
        False
    )


def create_render_camera(
    frame_count,
    character_height,
    center,
    cell_width,
    cell_height
):
    scene = (
        bpy.context.scene
    )

    settings = (
        get_render_settings(
            scene
        )
    )

    data = bpy.data.cameras.new(
        "__JOHAN_SPRITE_CAMERA_DATA"
    )

    camera = bpy.data.objects.new(
        "__JOHAN_SPRITE_CAMERA",
        data
    )

    bpy.context.collection.objects.link(
        camera
    )

    data.type = 'ORTHO'
    data.sensor_fit = 'HORIZONTAL'

    cell_world_height = (
        character_height
        * float(
            cell_height
        )
        / float(
            settings.character_pixel_height
        )
    )

    sheet_world_height = (
        cell_world_height
        * 8.0
    )

    render_width = float(
        cell_width
        * frame_count
    )

    render_height = float(
        cell_height
        * 8
    )

    aspect = (
        render_width
        / render_height
    )

    sheet_world_width = (
        sheet_world_height
        * aspect
    )

    data.ortho_scale = (
        sheet_world_width
    )

    elevation = math.radians(
        settings.camera_elevation_degrees
    )

    distance = max(
        sheet_world_height * 2.0,
        10.0
    )

    data.clip_start = max(
        character_height * 0.0001,
        0.001
    )

    data.clip_end = max(
        distance + sheet_world_width + sheet_world_height,
        character_height * 100.0,
        1000.0
    )

    horizontal = (
        math.cos(
            elevation
        )
        * distance
    )

    vertical = (
        math.sin(
            elevation
        )
        * distance
    )

    camera.location = Vector((
        center.x,
        center.y - horizontal,
        center.z + vertical,
    ))

    target = Vector((
        center.x,
        center.y,
        center.z
        + settings.vertical_aim_offset,
    ))

    direction = (
        target
        - camera.location
    )

    camera.rotation_euler = (
        direction.to_track_quat(
            '-Z',
            'Y'
        ).to_euler()
    )

    print(f"  Camera distance:    {distance:.4f}")
    print(
        f"  Camera clip:        {data.clip_start:.4f} - "
        f"{data.clip_end:.4f}"
    )

    bpy.context.view_layer.update()

    return (
        camera,
        sheet_world_width,
        sheet_world_height
    )


def delete_render_camera(camera):
    if not camera:
        return

    data = (
        camera.data
    )

    if camera.name in bpy.data.objects:
        bpy.data.objects.remove(
            camera,
            do_unlink=True
        )

    if (
        data
        and data.name in bpy.data.cameras
    ):
        bpy.data.cameras.remove(
            data
        )


def get_camera_axes(camera):
    rotation = (
        camera.matrix_world.to_quaternion()
    )

    right = (
        rotation
        @ Vector((
            1.0,
            0.0,
            0.0
        ))
    )

    up = (
        rotation
        @ Vector((
            0.0,
            1.0,
            0.0
        ))
    )

    return (
        right.normalized(),
        up.normalized()
    )

def get_stable_ground_pivot_adjustment(
    target,
    actions,
    camera,
    feet_world,
    pixels_per_world
):
    """Find one stable projected ground anchor from an Idle foot pose."""
    reference_action = next(
        (
            action
            for action in actions
            if action.name.casefold() == "idle"
        ),
        bpy.data.actions.get("Idle")
    )

    if not reference_action:
        reference_action = actions[0]

    foot_bones = [
        bone
        for bone in target.pose.bones
        if any(
            token in bone.name.casefold()
            for token in (
                "leftfoot",
                "rightfoot",
                "lefttoebase",
                "righttoebase",
                "lefttoe_end",
                "righttoe_end",
            )
        )
    ]

    if not foot_bones:
        raise RuntimeError(
            "Could not find foot bones for the stable sprite ground pivot."
        )

    scene = bpy.context.scene
    settings = get_render_settings(scene)
    old_action = target.animation_data.action
    old_frame = scene.frame_current
    old_pose_position = target.data.pose_position
    old_rotation = target.rotation_euler.copy()
    _, up_axis = get_camera_axes(camera)
    lowest_delta_y = float("-inf")

    try:
        target.data.pose_position = 'POSE'
        target.animation_data.action = reference_action
        reference_frame = int(round(reference_action.frame_range[0]))
        scene.frame_set(reference_frame)

        for direction_angle in DIRECTION_ANGLES:
            rotation = old_rotation.copy()
            rotation.z = (
                old_rotation.z
                + math.radians(
                    direction_angle
                    + settings.direction_offset_degrees
                )
            )
            target.rotation_euler = rotation
            bpy.context.view_layer.update()

            for bone in foot_bones:
                for local_point in (bone.head, bone.tail):
                    world_point = target.matrix_world @ local_point
                    image_delta_y = -(
                        world_point - feet_world
                    ).dot(up_axis) * pixels_per_world
                    lowest_delta_y = max(
                        lowest_delta_y,
                        image_delta_y
                    )

        adjustment = int(math.ceil(lowest_delta_y))
        print(
            f"Canonical ground reference: {reference_action.name}, "
            f"frame {reference_frame}, foot adjustment +{adjustment} px"
        )
        return adjustment

    finally:
        target.data.pose_position = old_pose_position
        target.animation_data.action = old_action
        target.rotation_euler = old_rotation
        scene.frame_set(old_frame)
        bpy.context.view_layer.update()


PROJECTILE_SOCKET_FILENAME = "ProjectileSockets.csv"
PROJECTILE_SOCKET_GAME_ANIMATIONS = {
    "Cast": "CastSpell",
    "Special": "Special1",
}
PROJECTILE_SOCKET_COLUMNS = (
    "Animation",
    "Direction",
    "Socket",
    "OriginX",
    "OriginY",
    "ForwardX",
    "ForwardY",
)


def _trim_trailing_csv_columns(row):
    result = list(row)

    while result and result[-1] == "":
        result.pop()

    return result


def _read_existing_projectile_sockets(path):
    if not os.path.isfile(path):
        return []

    with open(path, "r", encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream, delimiter=';')
        schema = _trim_trailing_csv_columns(next(reader, []))
        header = _trim_trailing_csv_columns(next(reader, []))

        if schema != ["SchemaVersion", "1"]:
            raise RuntimeError(
                f"Existing '{path}' does not use ProjectileSockets schema 1."
            )

        if header != list(PROJECTILE_SOCKET_COLUMNS):
            raise RuntimeError(
                f"Existing '{path}' has an unexpected header."
            )

        rows = []

        for line_number, source_row in enumerate(reader, 3):
            row = _trim_trailing_csv_columns(source_row)

            if not row:
                continue

            if len(row) != len(PROJECTILE_SOCKET_COLUMNS):
                raise RuntimeError(
                    f"Existing '{path}' row {line_number} has an unexpected column count."
                )

            rows.append(dict(zip(PROJECTILE_SOCKET_COLUMNS, row)))

        return rows


def _write_projectile_sockets(path, rows):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    handle, temporary = tempfile.mkstemp(
        prefix=".ProjectileSockets-",
        suffix=".tmp",
        dir=os.path.dirname(path)
    )

    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream, delimiter=';', lineterminator='\n')
            writer.writerow(("SchemaVersion", "1"))
            writer.writerow(PROJECTILE_SOCKET_COLUMNS)

            for row in rows:
                writer.writerow(tuple(row[column] for column in PROJECTILE_SOCKET_COLUMNS))

        os.replace(temporary, path)

    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def export_projectile_sockets():
    target = rig.get_target()
    actions = get_selected_generated_actions()
    scene = bpy.context.scene
    settings = get_render_settings(scene)

    if not target.animation_data:
        target.animation_data_create()

    export_actions = []

    for action in actions:
        mapping = animation_sets.get_mapping(scene, action.name)

        if not mapping or mapping.attack_event_frame < 0:
            continue

        if not action.frame_range[0] <= mapping.attack_event_frame <= action.frame_range[1]:
            raise RuntimeError(
                f"{action.name}: Attack Event Frame is outside the animation timeline."
            )

        export_actions.append((action, mapping))

    if not export_actions:
        raise RuntimeError(
            "None of the selected animations has an Attack Event Frame."
        )

    marker_pairs = release_effects.get_marker_pairs()

    if not marker_pairs:
        raise RuntimeError(
            "No complete PROJECTILE_ORIGIN / PROJECTILE_DIRECTION marker pair exists."
        )

    sockets = []

    for pair in marker_pairs:
        root, origin, direction = pair[:3]

        if root.name == equipment.RIGHT_ROOT_NAME:
            socket_name = "Right"
        elif root.name == equipment.LEFT_ROOT_NAME:
            socket_name = "Left"
        else:
            continue

        sockets.append((socket_name, origin, direction))

    if not sockets:
        raise RuntimeError("No supported Right or Left projectile socket exists.")

    body_meshes = get_character_body_meshes(target)
    (
        canonical_character_height,
        canonical_character_center,
        feet_world,
        _rest_body_points,
    ) = get_canonical_character_framing(target, body_meshes)
    pixels_per_world = (
        float(settings.character_pixel_height)
        / float(canonical_character_height)
    )
    original_action = target.animation_data.action
    original_frame = scene.frame_current
    original_rotation = target.rotation_euler.copy()
    reference_camera = None
    rows = []

    try:
        (
            reference_camera,
            _reference_sheet_width,
            _reference_sheet_height,
        ) = create_render_camera(
            1,
            canonical_character_height,
            canonical_character_center,
            settings.cell_width,
            settings.cell_height
        )
        right_axis, up_axis = get_camera_axes(reference_camera)
        ground_adjustment = get_stable_ground_pivot_adjustment(
            target,
            [action for action, _mapping in export_actions],
            reference_camera,
            feet_world,
            pixels_per_world
        )

        for action, mapping in export_actions:
            game_animation = PROJECTILE_SOCKET_GAME_ANIMATIONS.get(
                action.name,
                action.name
            )
            target.animation_data.action = action
            scene.frame_set(int(mapping.attack_event_frame))

            for direction_name, direction_angle in zip(DIRECTION_NAMES, DIRECTION_ANGLES):
                rotation = original_rotation.copy()
                rotation.z = original_rotation.z + math.radians(
                    direction_angle + settings.direction_offset_degrees
                )
                target.rotation_euler = rotation
                bpy.context.view_layer.update()

                for socket_name, origin, direction in sockets:
                    origin_world = origin.matrix_world.translation.copy()
                    direction_world = direction.matrix_world.translation.copy()
                    origin_delta = origin_world - feet_world
                    forward_delta = direction_world - origin_world
                    forward_x = forward_delta.dot(right_axis)
                    forward_y = -forward_delta.dot(up_axis)
                    forward_length = math.hypot(forward_x, forward_y)

                    if forward_length <= 0.000001:
                        raise RuntimeError(
                            f"{action.name} {direction_name} {socket_name} projectile direction has no projected length."
                        )

                    rows.append({
                        "Animation": game_animation,
                        "Direction": direction_name,
                        "Socket": socket_name,
                        "OriginX": f"{origin_delta.dot(right_axis) * pixels_per_world:.6f}",
                        "OriginY": f"{-origin_delta.dot(up_axis) * pixels_per_world - ground_adjustment:.6f}",
                        "ForwardX": f"{forward_x / forward_length:.6f}",
                        "ForwardY": f"{forward_y / forward_length:.6f}",
                    })

    finally:
        delete_render_camera(reference_camera)
        target.animation_data.action = original_action
        target.rotation_euler = original_rotation
        scene.frame_set(original_frame)
        bpy.context.view_layer.update()

    output_folder = get_sprite_output_folder(create=False)

    if not os.path.isdir(output_folder):
        raise RuntimeError(
            f"Unit sprite folder does not exist: {output_folder}"
        )

    path = os.path.join(output_folder, PROJECTILE_SOCKET_FILENAME)
    selected_names = {
        PROJECTILE_SOCKET_GAME_ANIMATIONS.get(action.name, action.name)
        for action, _mapping in export_actions
    }
    preserved = [
        row
        for row in _read_existing_projectile_sockets(path)
        if row["Animation"] not in selected_names
    ]
    direction_order = {name: index for index, name in enumerate(DIRECTION_NAMES)}
    socket_order = {"Right": 0, "Left": 1}
    combined = preserved + rows
    combined.sort(key=lambda row: (
        row["Animation"].casefold(),
        direction_order.get(row["Direction"], len(DIRECTION_NAMES)),
        socket_order.get(row["Socket"], 2),
    ))
    _write_projectile_sockets(path, combined)
    print(f"Projectile sockets: {len(rows)} row(s) -> {path}")
    return path, len(rows)


def create_area_light(
    name,
    location,
    target,
    energy,
    size,
    shadow
):
    data = bpy.data.lights.new(
        name + "_DATA",
        type='AREA'
    )

    data.energy = (
        energy
    )

    data.shape = (
        'DISK'
    )

    data.size = (
        size
    )

    if hasattr(
        data,
        "use_shadow"
    ):
        data.use_shadow = (
            shadow
        )

    light = bpy.data.objects.new(
        name,
        data
    )

    bpy.context.collection.objects.link(
        light
    )

    light.location = (
        location
    )

    direction = (
        target
        - location
    )

    light.rotation_euler = (
        direction.to_track_quat(
            '-Z',
            'Y'
        ).to_euler()
    )

    return light


def create_sun_light(
    name,
    rotation,
    energy,
    shadow
):
    data = bpy.data.lights.new(
        name + "_DATA",
        type='SUN'
    )

    data.energy = (
        energy
    )

    if hasattr(
        data,
        "use_shadow"
    ):
        data.use_shadow = (
            shadow
        )

    light = bpy.data.objects.new(
        name,
        data
    )

    bpy.context.collection.objects.link(
        light
    )

    light.rotation_euler = (
        rotation
    )

    return light


def create_sprite_lighting(
    sheet_center,
    sheet_world_width,
    sheet_world_height
):
    settings = (
        get_render_settings(
            bpy.context.scene
        )
    )

    contrast = max(
        0.0,
        min(
            1.0,
            settings.lighting_contrast
        )
    )

    #
    # Use a Sun for the key so every static pose in the atlas receives exactly
    # the same directional illumination.  An Area light is positional: even
    # when placed very far away, its falloff and soft-shadow samples vary from
    # cell to cell and become visible as flicker during sprite playback.
    #
    key_energy = (
        settings.light_strength
        / 700.0
        * 3.0
    )

    key_direction = Vector((
        -1.0,
        -1.0,
         1.5,
    )).normalized()

    key_rotation = (
        (-key_direction).to_track_quat(
            '-Z',
            'Y'
        ).to_euler()
    )

    key = create_sun_light(
        "__JOHAN_LIGHT_KEY",
        key_rotation,
        key_energy,
        False
    )

    #
    # Lighting Contrast directly changes the amount of illumination reaching
    # surfaces facing away from the key.
    #
    # Contrast 0:
    #     strong fill, stronger ambient
    #
    # Contrast 1:
    #     weak fill, weak ambient
    #
    fill_ratio = lerp(
        1.00,
        0.08,
        contrast
    )

    rim_ratio = lerp(
        0.35,
        0.15,
        contrast
    )

    fill_energy = (
        settings.light_strength
        / 700.0
        * fill_ratio
    )

    rim_energy = (
        settings.light_strength
        / 700.0
        * rim_ratio
    )

    fill = create_sun_light(
        "__JOHAN_LIGHT_FILL",
        (
            math.radians(50.0),
            0.0,
            math.radians(120.0)
        ),
        fill_energy,
        False
    )

    rim = create_sun_light(
        "__JOHAN_LIGHT_RIM",
        (
            math.radians(25.0),
            0.0,
            math.radians(180.0)
        ),
        rim_energy,
        False
    )

    print(
        f"  Lighting contrast: {contrast:.2f}"
    )

    print(
        "  Key type:          Sun (uniform, shadowless)"
    )

    print(
        f"  Fill ratio:        {fill_ratio:.2f}"
    )

    print(
        f"  Rim ratio:         {rim_ratio:.2f}"
    )

    return [
        key,
        fill,
        rim,
    ]


def delete_lights(lights):
    for light in lights:
        if not light:
            continue

        data = (
            light.data
        )

        if light.name in bpy.data.objects:
            bpy.data.objects.remove(
                light,
                do_unlink=True
            )

        if (
            data
            and data.name in bpy.data.lights
        ):
            bpy.data.lights.remove(
                data
            )


def configure_world(scene):
    settings = (
        get_render_settings(
            scene
        )
    )

    if not scene.world:
        world = bpy.data.worlds.new(
            "__JOHAN_SPRITE_WORLD"
        )

        scene.world = (
            world
        )

    scene.world.use_nodes = (
        True
    )

    background = (
        scene.world.node_tree.nodes.get(
            "Background"
        )
    )

    if not background:
        raise RuntimeError(
            "Could not find World Background node."
        )

    contrast = max(
        0.0,
        min(
            1.0,
            settings.lighting_contrast
        )
    )

    #
    # Contrast also affects ambient illumination.
    #
    # At the default contrast of 0.4:
    #
    # multiplier = 1.10
    #
    # so World Strength 0.5 becomes approximately 0.55.
    #
    ambient_multiplier = lerp(
        1.5,
        0.5,
        contrast
    )

    effective_world_strength = (
        settings.world_strength
        * ambient_multiplier
    )

    background.inputs[
        "Color"
    ].default_value = (
        0.8,
        0.8,
        0.8,
        1.0
    )

    background.inputs[
        "Strength"
    ].default_value = (
        effective_world_strength
    )

    print(
        f"  World base:         {settings.world_strength:.2f}"
    )

    print(
        f"  World effective:    {effective_world_strength:.2f}"
    )


def hide_existing_scene_lights():
    states = []

    for obj in bpy.data.objects:
        if obj.type != 'LIGHT':
            continue

        states.append((
            obj,
            obj.hide_render
        ))

        obj.hide_render = (
            True
        )

    bpy.context.view_layer.update()

    return states


def restore_scene_lights(states):
    for (
        obj,
        old_hide_render
    ) in states:
        # Frame-change preview updates can remove temporary effect lights while
        # a sprite render is running.  Blender keeps the Python reference, but
        # any RNA property access (including obj.name) then raises ReferenceError.
        try:
            is_live = (
                obj.name in bpy.data.objects
            )
        except ReferenceError:
            is_live = False

        if not is_live:
            continue

        obj.hide_render = (
            old_hide_render
        )

    bpy.context.view_layer.update()


def hide_original_sources(
    armature,
    source_meshes
):
    objects = set()

    objects.add(
        armature
    )

    for obj in armature.children_recursive:
        objects.add(
            obj
        )

    for obj in source_meshes:
        objects.add(
            obj
        )

    states = []

    for obj in objects:
        states.append((
            obj,
            obj.hide_render
        ))

        obj.hide_render = (
            True
        )

    bpy.context.view_layer.update()

    return states


def restore_render_visibility(
    states
):
    for (
        obj,
        hide_render
    ) in states:
        try:
            is_live = (
                obj.name in bpy.data.objects
            )
        except ReferenceError:
            is_live = False

        if is_live:
            obj.hide_render = (
                hide_render
            )

    bpy.context.view_layer.update()


def build_snapshot_grid(
    target,
    action,
    camera,
    collection,
    source_meshes,
    frames,
    base_rotation,
    sheet_world_width,
    sheet_world_height,
    trail_enabled=False,
    trail_color=defaults.TRAIL_COLOR,
    trail_fade_length=defaults.TRAIL_FADE_LENGTH,
    trail_start_frame=defaults.TRAIL_START_FRAME,
    trail_duration=defaults.TRAIL_DURATION,
    trail_core_brightness=defaults.TRAIL_CORE_BRIGHTNESS,
    trail_edge_softness=defaults.TRAIL_EDGE_SOFTNESS,
    trail_noise=defaults.TRAIL_NOISE,
    trail_custom_material=None,
    trail_emit_light=True,
    trail_marker_pairs=None,
    release_jobs=None
):
    scene = (
        bpy.context.scene
    )

    settings = (
        get_render_settings(
            scene
        )
    )

    right_axis, up_axis = (
        get_camera_axes(
            camera
        )
    )

    frame_count = (
        len(frames)
    )

    cell_world_width = (
        sheet_world_width
        / float(frame_count)
    )

    cell_world_height = (
        sheet_world_height
        / 8.0
    )

    print(
        f"  Cell world size: "
        f"{cell_world_width:.4f} x "
        f"{cell_world_height:.4f}"
    )

    x_center = (
        float(frame_count - 1)
        * 0.5
    )

    y_center = (
        3.5
    )

    for (
        direction_index,
        direction_angle
    ) in enumerate(
        DIRECTION_ANGLES
    ):
        render_angle = (
            direction_angle
            + settings.direction_offset_degrees
        )

        rotation = (
            base_rotation.copy()
        )

        rotation.z = (
            base_rotation.z
            + math.radians(
                render_angle
            )
        )

        target.rotation_euler = (
            rotation
        )

        bpy.context.view_layer.update()

        #
        # Trail paths are sampled separately for each direction because the
        # character root rotation changes the world-space path of the weapon.
        #
        # Sampling is done at EVERY animation frame, regardless of sprite
        # Frame Step, so a Frame Step of 6 does not turn the trail into a
        # coarse six-frame polygon.
        #
        trail_paths = []
        sampled_release_jobs = []

        if (
            trail_enabled
            and trail_marker_pairs
        ):
            action_start = int(round(action.frame_range[0]))
            action_end = int(round(action.frame_range[1]))
            active_trail_start = max(action_start, int(trail_start_frame))
            active_trail_stop = (
                action_end + 1
                if int(trail_duration) == 0
                else active_trail_start + int(trail_duration)
            )
            trail_paths = (
                trails.sample_trail_paths(
                    action,
                    trail_marker_pairs,
                    min(max(frames), active_trail_stop - 1),
                    first_frame=active_trail_start - trail_fade_length
                )
            )

        for release_job in release_jobs or []:
            sampled_release_jobs.append({
                "hand": release_job["hand"],
                "settings": release_job["settings"],
                "paths": release_effects.sample_marker_paths(
                    action,
                    [release_job["pair"]],
                    max(frames)
                ),
            })

        for (
            column,
            frame
        ) in enumerate(
            frames
        ):
            scene.frame_set(
                frame
            )

            bpy.context.view_layer.update()

            snapshots = (
                create_snapshot_meshes(
                    source_meshes,
                    collection
                )
            )

            trail_objects = []
            release_objects = []

            if (
                trail_paths
                and active_trail_start
                <= frame
                < active_trail_stop + trail_fade_length
            ):
                trail_objects = (
                    trails.create_trails_from_paths(
                        action,
                        frame,
                        trail_fade_length,
                        trail_color,
                        trail_core_brightness,
                        trail_edge_softness,
                        trail_noise,
                        collection,
                        trail_paths,
                        trail_custom_material,
                        trail_emit_light
                    )
                )

            if sampled_release_jobs:
                previous_frame = (
                    frames[column - 1]
                    if column > 0
                    else int(round(action.frame_range[0])) - 1
                )
                for release_job in sampled_release_jobs:
                    release_settings = release_job["settings"]
                    effect_frame = release_effects.get_visible_effect_frame(
                        previous_frame,
                        frame,
                        release_settings["frame"],
                        release_settings["duration"]
                    )

                    if effect_frame is None:
                        continue

                    release_objects.extend(
                        release_effects.create_effects_from_paths(
                            release_job["paths"],
                            effect_frame,
                            release_settings["frame"],
                            release_settings["duration"],
                            release_settings["shape"],
                            release_settings["size"],
                            release_settings["color"],
                            release_settings["brightness"],
                            release_settings["reversed_cone"],
                            release_settings["cone_length"],
                            release_settings["cone_radius"],
                            release_settings["cone_radius_2"],
                            release_settings["cone_curve"],
                            release_settings["cone_base_roundness"],
                            release_settings["custom_material"],
                            collection,
                            release_settings["energy_palette"],
                            release_settings["size_start"],
                            release_settings["size_end"],
                            release_settings["length_start"],
                            release_settings["length_end"],
                            release_settings["peak"],
                            release_settings["emit_light"],
                            release_settings["arc_thickness"]
                        )
                    )

            cell_x = (
                float(column)
                - x_center
            )

            cell_y = (
                y_center
                - float(direction_index)
            )

            offset = (
                right_axis
                * (
                    cell_x
                    * cell_world_width
                )
                + up_axis
                * (
                    cell_y
                    * cell_world_height
                )
            )

            translate_snapshots(
                snapshots,
                offset
            )

            if trail_objects:
                translate_snapshots(
                    trail_objects,
                    offset
                )

            if release_objects:
                translate_snapshots(
                    release_objects,
                    offset
                )


def render_action_sheet(
    target,
    action,
    original_rotation,
    source_meshes,
    canonical_character_height,
    canonical_character_center,
    feet_world,
    ground_pivot_y_adjustment,
    cell_width=None,
    cell_height=None,
    attempt=0
):
    scene = (
        bpy.context.scene
    )

    settings = (
        get_render_settings(
            scene
        )
    )

    cell_width = int(cell_width or settings.cell_width)
    cell_height = int(cell_height or settings.cell_height)

    frames = (
        get_action_frames(
            action,
            get_action_frame_step(settings, action)
        )
    )

    frame_count = (
        len(frames)
    )

    mapping = (
        animation_sets.get_mapping(
            scene,
            action.name
        )
    )

    right_trail_enabled = bool(mapping and mapping.trail_enabled)
    left_trail_enabled = bool(mapping and mapping.left_trail_enabled)
    trail_enabled = right_trail_enabled or left_trail_enabled

    trail_color = (
        tuple(mapping.trail_color)
        if mapping
        else defaults.TRAIL_COLOR
    )

    trail_fade_length = (
        mapping.trail_fade_length
        if mapping
        else defaults.TRAIL_FADE_LENGTH
    )

    trail_start_frame = (
        mapping.trail_start_frame
        if mapping
        else defaults.TRAIL_START_FRAME
    )

    trail_duration = (
        mapping.trail_duration
        if mapping
        else defaults.TRAIL_DURATION
    )

    trail_core_brightness = (
        mapping.trail_core_brightness
        if mapping
        else defaults.TRAIL_CORE_BRIGHTNESS
    )

    trail_edge_softness = (
        mapping.trail_edge_softness
        if mapping
        else defaults.TRAIL_EDGE_SOFTNESS
    )

    trail_noise = (
        mapping.trail_noise
        if mapping
        else defaults.TRAIL_NOISE
    )

    trail_custom_material = (
        mapping.trail_custom_material
        if (
            mapping
            and mapping.trail_shader_mode == 'CUSTOM'
        )
        else None
    )

    trail_emit_light = bool(mapping and mapping.trail_emit_light)

    trail_marker_pairs = []
    release_jobs = []

    if trail_enabled:
        trail_marker_pairs = (
            trails.get_trail_pairs(right_trail_enabled, left_trail_enabled)
        )

        if not trail_marker_pairs:
            raise RuntimeError(
                f"Trail is enabled for '{action.name}', but no complete marker pair "
                f"was found for the enabled hand(s)."
            )

        print(
            f"  Trail: {'right + left' if right_trail_enabled and left_trail_enabled else 'right' if right_trail_enabled else 'left'}, "
            f"start={trail_start_frame}, "
            f"duration={'action end' if trail_duration == 0 else trail_duration}, "
            f"fade={trail_fade_length} frame(s), "
            f"core={trail_core_brightness:.1f}, "
            f"soft={trail_edge_softness:.2f}, "
            f"breakup={trail_noise:.2f}, "
            f"marker pairs={len(trail_marker_pairs)}"
        )

    if mapping:
        release_jobs = release_effects.get_release_jobs(mapping)
        pair_roots = {
            pair[0].name
            for pair in release_effects.get_marker_pairs()
        }

        if (
            mapping.release_effect_enabled
            and equipment.RIGHT_ROOT_NAME not in pair_roots
            and not (
                equipment.LEFT_ROOT_NAME in pair_roots
                and not mapping.left_release_effect_enabled
            )
        ):
            raise RuntimeError(
                f"Right Release Effect is enabled for '{action.name}', but "
                f"RIGHT_ROOT has no complete release marker pair."
            )

        if (
            mapping.left_release_effect_enabled
            and equipment.LEFT_ROOT_NAME not in pair_roots
        ):
            raise RuntimeError(
                f"Left Release Effect is enabled for '{action.name}', but "
                f"LEFT_ROOT has no complete release marker pair."
            )

        for release_job in release_jobs:
            release_settings = release_job["settings"]
            print(
                f"  {release_job['hand']} Release Effect: "
                f"{release_settings['shape']}, "
                f"frame={release_settings['frame']}, "
                f"duration={release_settings['duration']}"
            )

    target.animation_data.action = (
        action
    )

    target.rotation_euler = (
        original_rotation
    )

    scene.frame_set(
        frames[0]
    )

    bpy.context.view_layer.update()

    #
    # IMPORTANT:
    #
    # Do not calculate camera scale or center from this Action.
    #
    # Every Action shares both:
    #
    #   canonical_character_height
    #   canonical_character_center
    #
    # calculated once from the equipment-free REST-pose body.
    #
    configure_sheet_render(
        scene,
        frame_count,
        cell_width,
        cell_height
    )

    (
        camera,
        sheet_world_width,
        sheet_world_height
    ) = create_render_camera(
        frame_count,
        canonical_character_height,
        canonical_character_center,
        cell_width,
        cell_height
    )

    scene.camera = (
        camera
    )

    print(
        f"  Output frames: "
        f"{frame_count}"
    )

    print(
        f"  Sheet pixels: "
        f"{frame_count * cell_width} x "
        f"{8 * cell_height}"
    )

    collection = (
        create_temp_collection()
    )

    visibility = []
    lights = []
    retry_dimensions = None
    alpha_analysis = None
    warnings = []
    pixels_per_world = (
        float(settings.character_pixel_height)
        / float(canonical_character_height)
    )
    right_axis, up_axis = get_camera_axes(camera)
    camera_target = canonical_character_center + Vector((
        0.0, 0.0, settings.vertical_aim_offset
    ))
    feet_delta = feet_world - camera_target
    pivot_x = int(round(
        cell_width * 0.5 + feet_delta.dot(right_axis) * pixels_per_world
    ))
    pivot_y = int(round(
        cell_height * 0.5 - feet_delta.dot(up_axis) * pixels_per_world
    )) + int(ground_pivot_y_adjustment)
    output_path = os.path.join(
        get_sprite_output_folder(),
        sanitize_filename(action.name) + ".png"
    )

    try:
        build_snapshot_grid(
            target,
            action,
            camera,
            collection,
            source_meshes,
            frames,
            original_rotation,
            sheet_world_width,
            sheet_world_height,
            trail_enabled,
            trail_color,
            trail_fade_length,
            trail_start_frame,
            trail_duration,
            trail_core_brightness,
            trail_edge_softness,
            trail_noise,
            trail_custom_material,
            trail_emit_light,
            trail_marker_pairs,
            release_jobs
        )

        visibility = (
            hide_original_sources(
                target,
                source_meshes
            )
        )

        lights = (
            create_sprite_lighting(
                canonical_character_center,
                sheet_world_width,
                sheet_world_height
            )
        )

        scene.render.filepath = (
            output_path
        )

        print(
            f"  Static poses: "
            f"{frame_count * 8}"
        )

        print(
            "  Eevee renders: 1"
        )

        result = (
            bpy.ops.render.render(
                write_still=True
            )
        )

        if 'FINISHED' not in result:
            raise RuntimeError(
                f"Render failed for '{action.name}'."
            )

        alpha_analysis = analyze_sprite_alpha(
            output_path, frame_count, cell_width, cell_height
        )

        if len(alpha_analysis["blank_cells"]) == frame_count * 8:
            raise RuntimeError(
                f"'{action.name}' rendered completely transparent even though "
                "snapshot geometry was created. Check the Blender console for "
                "snapshot and camera diagnostics."
            )

        if alpha_analysis["blank_cells"]:
            warnings.append(
                f"{len(alpha_analysis['blank_cells'])} logical cells are blank"
            )

        if alpha_analysis["touch_x"] or alpha_analysis["touch_y"]:
            if attempt >= 5:
                raise RuntimeError(
                    f"'{action.name}' still touches a cell boundary after "
                    f"{attempt + 1} render attempts."
                )

            next_width = cell_width
            next_height = cell_height

            if alpha_analysis["touch_x"]:
                next_width = round_up(max(cell_width + 16, cell_width * 1.25), 8)

            if alpha_analysis["touch_y"]:
                next_height = round_up(max(cell_height + 16, cell_height * 1.25), 8)

            if next_width > 2048 or next_height > 2048:
                raise RuntimeError(
                    f"Required cell for '{action.name}' exceeds 2048 pixels."
                )

            retry_dimensions = (next_width, next_height)

    finally:
        delete_lights(
            lights
        )

        restore_render_visibility(
            visibility
        )

        delete_temp_collection(
            collection
        )

        delete_render_camera(
            camera
        )

        target.rotation_euler = (
            original_rotation
        )

        bpy.context.view_layer.update()

    if retry_dimensions:
        print(
            f"  Cell boundary reached; retrying at "
            f"{retry_dimensions[0]}x{retry_dimensions[1]}"
        )
        return render_action_sheet(
            target,
            action,
            original_rotation,
            source_meshes,
            canonical_character_height,
            canonical_character_center,
            feet_world,
            ground_pivot_y_adjustment,
            retry_dimensions[0],
            retry_dimensions[1],
            attempt + 1
        )

    return {
        "animation": action.name,
        "output_path": output_path,
        "frame_count": frame_count,
        "cell_width": cell_width,
        "cell_height": cell_height,
        "pivot_x": pivot_x,
        "pivot_y": pivot_y,
        "warnings": warnings,
        "alpha_analysis": alpha_analysis,
    }


def resolve_playback(mapping, action):
    animation_name = action.name
    value = mapping.playback if mapping else 'AUTO'

    if value == 'AUTO':
        stored = str(action.get("johan_playback", "")).upper()
        value = stored or defaults.ANIMATION_PLAYBACK_DEFAULTS.get(animation_name)

    exact = {
        'LOOP': 'Loop',
        'ONCE': 'Once',
        'PINGPONG': 'PingPong',
    }

    if value not in exact:
        raise RuntimeError(
            f"Playback for '{animation_name}' cannot be determined reliably. "
            f"Select Loop, Once or PingPong in its animation settings."
        )

    return exact[value]


def get_cyclic_contact_regions(mask):
    count = len(mask)

    if count == 0 or not any(mask) or all(mask):
        return []

    break_index = next(index for index, active in enumerate(mask) if not active)
    regions = []
    current = []

    for offset in range(1, count + 1):
        index = (break_index + offset) % count

        if mask[index]:
            current.append(index)
        elif current:
            regions.append(current)
            current = []

    if current:
        regions.append(current)

    return regions


def analyze_locomotion_distance(target, action, character_height, pixels_per_world):
    if action.name.lower() not in {'walk', 'run'}:
        return 0.0, []

    foot_name_pairs = (
        ("mixamorig:LeftToeBase", "mixamorig:RightToeBase"),
        ("toe_l", "toe_r"),
        ("LeftToeBase", "RightToeBase"),
        ("mixamorig:LeftFoot", "mixamorig:RightFoot"),
        ("foot_l", "foot_r"),
        ("LeftFoot", "RightFoot"),
    )
    foot_names = next((
        pair for pair in foot_name_pairs
        if target.pose.bones.get(pair[0]) and target.pose.bones.get(pair[1])
    ), None)
    hips = (
        target.pose.bones.get("mixamorig:Hips")
        or target.pose.bones.get("pelvis")
        or target.pose.bones.get("Hips")
    )

    if not foot_names or not hips:
        raise RuntimeError(
            f"Cannot calculate DistancePerCycle for '{action.name}': "
            "required foot or hips bones were not found."
        )

    from . import animations

    scene = bpy.context.scene
    old_action = target.animation_data.action if target.animation_data else None
    old_frame = scene.frame_current
    start = int(round(action.frame_range[0]))
    end = int(round(action.frame_range[1]))
    samples = []

    try:
        animations.assign_action_to_target(target, action)

        for frame in range(start, end + 1):
            scene.frame_set(frame)
            bpy.context.view_layer.update()
            left = target.matrix_world @ target.pose.bones[foot_names[0]].head
            right = target.matrix_world @ target.pose.bones[foot_names[1]].head
            root = target.matrix_world @ hips.head
            samples.append((frame, left.copy(), right.copy(), root.copy()))

    finally:
        if old_action:
            animations.assign_action_to_target(target, old_action)
        elif target.animation_data:
            target.animation_data.action = None

        scene.frame_set(old_frame)
        bpy.context.view_layer.update()

    if len(samples) < 4:
        raise RuntimeError(
            f"Cannot calculate DistancePerCycle for '{action.name}': "
            "the action contains too few frames."
        )

    # Looping Mixamo clips normally duplicate their first pose at the final
    # frame. Remove that duplicate from cyclic contact and PCA analysis.
    first = samples[0]
    last = samples[-1]
    duplicate_error = max(
        ((first[1] - first[3]) - (last[1] - last[3])).length,
        ((first[2] - first[3]) - (last[2] - last[3])).length,
    )
    cycle_samples = samples[:-1] if duplicate_error <= character_height * 0.02 else samples

    relative_points = []
    for sample in cycle_samples:
        relative_points.append(sample[1] - sample[3])
        relative_points.append(sample[2] - sample[3])

    mean_x = sum(point.x for point in relative_points) / len(relative_points)
    mean_y = sum(point.y for point in relative_points) / len(relative_points)
    covariance_xx = sum((point.x - mean_x) ** 2 for point in relative_points)
    covariance_yy = sum((point.y - mean_y) ** 2 for point in relative_points)
    covariance_xy = sum(
        (point.x - mean_x) * (point.y - mean_y) for point in relative_points
    )
    axis_angle = 0.5 * math.atan2(
        2.0 * covariance_xy,
        covariance_xx - covariance_yy
    )
    forward_x = math.cos(axis_angle)
    forward_y = math.sin(axis_angle)

    foot_estimates = []
    contact_counts = []
    contact_distance_sum = 0.0
    contact_interval_count = 0

    for foot_index in (1, 2):
        heights = [sample[foot_index].z for sample in cycle_samples]
        minimum_height = min(heights)
        height_range = max(heights) - minimum_height
        contact_limit = minimum_height + max(
            character_height * 0.01,
            height_range * 0.20
        )
        contact_mask = [height <= contact_limit for height in heights]
        regions = get_cyclic_contact_regions(contact_mask)

        if not regions:
            raise RuntimeError(
                f"Cannot calculate DistancePerCycle for '{action.name}': "
                f"no reliable {foot_names[foot_index - 1]} contact was found."
            )

        # Select a stable representative inside every contact region. These
        # are equivalent same-foot contact poses on successive gait cycles.
        contact_frames = []
        for region in regions:
            representative = min(
                region,
                key=lambda index: (
                    heights[index],
                    abs(
                        heights[(index + 1) % len(heights)]
                        - heights[(index - 1) % len(heights)]
                    )
                )
            )
            contact_frames.append(cycle_samples[representative][0])

        # For an in-place clip, the distance that prevents foot sliding is
        # the planted foot's travel relative to the fixed character origin.
        # Subtracting the animated hips incorrectly removes pelvis sway and
        # severely underestimates stride for large, hunched characters.
        projections = [
            sample[foot_index].x * forward_x
            + sample[foot_index].y * forward_y
            for sample in cycle_samples
        ]

        for region in regions:
            if len(region) < 2:
                continue

            region_distance = 0.0

            for region_index in range(1, len(region)):
                previous_index = region[region_index - 1]
                current_index = region[region_index]
                region_distance += projections[current_index] - projections[previous_index]

            contact_distance_sum += abs(region_distance)
            contact_interval_count += len(region) - 1

        # max-min already measures this foot's full excursion over the exported
        # looping clip. Multiple low-height regions can occur within that one
        # cycle (especially with toe bones), so their count must not multiply
        # the gait distance.
        stride_world = max(projections) - min(projections)
        foot_estimates.append(stride_world)
        contact_counts.append(len(contact_frames))

    root_delta = samples[-1][3] - samples[0][3]
    root_distance = abs(root_delta.x * forward_x + root_delta.y * forward_y)

    excursion_distance = 2.0 * sum(foot_estimates) / len(foot_estimates)

    if root_distance > character_height * 0.05:
        distance_world = root_distance
        method = "root motion"
    elif contact_interval_count > 0:
        contact_distance = (
            contact_distance_sum
            / contact_interval_count
            * len(cycle_samples)
        )

        if 0.5 * excursion_distance <= contact_distance <= 2.0 * excursion_distance:
            distance_world = contact_distance
            method = "contact-locked in-place gait cycle"
        else:
            distance_world = excursion_distance
            method = "in-place full gait cycle (contact estimate rejected)"
    else:
        # An in-place foot's forward-to-backward travel represents one step.
        # A complete same-foot-contact gait cycle contains two alternating
        # steps (left then right), so convert the averaged step length to the
        # full cycle distance required by Animation.csv.
        distance_world = excursion_distance
        method = "in-place full gait cycle"

    if distance_world <= 0.0:
        raise RuntimeError(
            f"Calculated DistancePerCycle for '{action.name}' is not positive."
        )

    warnings = []
    smaller = min(foot_estimates)
    larger = max(foot_estimates)

    if smaller > 0.0 and larger / smaller > 1.25:
        warnings.append(
            f"left/right locomotion distance estimates differ by "
            f"{(larger / smaller - 1.0) * 100.0:.1f}%"
        )

    distance_pixels = distance_world * pixels_per_world
    print(
        f"  Locomotion: {method}, contacts={contact_counts[0]}/{contact_counts[1]}, "
        f"contact intervals={contact_interval_count}, "
        f"feet={foot_estimates[0] * pixels_per_world:.2f}/"
        f"{foot_estimates[1] * pixels_per_world:.2f} px, "
        f"DistancePerCycle={distance_pixels:.2f} px"
    )
    return distance_pixels, warnings


def write_animation_csv(folder, rows):
    if not rows:
        raise RuntimeError("Cannot write Animation.csv without animations.")

    valid_playback = {'Loop', 'Once', 'PingPong'}
    collider_values = {
        row["collider_radius"]
        for row in rows
    }

    if len(collider_values) != 1:
        raise RuntimeError("Unit collider radius differs between animations.")

    animations = set()
    png_paths = set()

    for row in rows:
        animation = row["animation"]
        if animation in animations:
            raise RuntimeError(f"Animation '{animation}' has multiple CSV rows.")
        animations.add(animation)

        if row["duration"] <= 0.0:
            raise RuntimeError(f"'{animation}' has a nonpositive Duration.")
        if row["playback"] not in valid_playback:
            raise RuntimeError(f"'{animation}' has invalid Playback.")
        if row["collider_radius"] <= 0:
            raise RuntimeError(f"'{animation}' has a nonpositive ColliderRadius.")
        is_locomotion = animation.lower() in {'walk', 'run'}
        if is_locomotion and row["distance_per_cycle"] <= 0.0:
            raise RuntimeError(f"'{animation}' has a nonpositive DistancePerCycle.")
        if not is_locomotion and row["distance_per_cycle"] != 0.0:
            raise RuntimeError(
                f"Non-locomotion animation '{animation}' must have DistancePerCycle 0."
            )
        if not (0 <= row["pivot_x"] < row["cell_width"]):
            raise RuntimeError(f"'{animation}' PivotX lies outside its cell.")
        if not (0 <= row["pivot_y"] < row["cell_height"]):
            raise RuntimeError(f"'{animation}' PivotY lies outside its cell.")
        if row["alpha_analysis"]["touch_x"] or row["alpha_analysis"]["touch_y"]:
            raise RuntimeError(f"'{animation}' contains pixels on a cell boundary.")

        expected_name = animation + ".png"
        if os.path.basename(row["output_path"]) != expected_name:
            raise RuntimeError(
                f"PNG for '{animation}' is not named '{expected_name}'."
            )
        if not os.path.isfile(row["output_path"]):
            raise RuntimeError(f"Missing PNG for '{animation}'.")
        png_paths.add(os.path.normcase(os.path.abspath(row["output_path"])))

    if len(png_paths) != len(rows):
        raise RuntimeError("Every exported PNG must have exactly one CSV row.")

    unit_name = os.path.basename(os.path.normpath(folder))
    csv_path = os.path.join(folder, f"Animation_{unit_name}.csv")
    legacy_fieldnames = (
        "Animation", "Duration", "Playback", "CellWidth", "CellHeight",
        "PivotX", "PivotY", "ColliderRadius", "DistancePerCycle"
    )
    stride_fieldnames = legacy_fieldnames + ("StrideScale",)
    fieldnames = stride_fieldnames + ("AttackEventProgress",)
    schema_line = "SchemaVersion;1"
    merged_rows = {}

    if os.path.isfile(csv_path):
        with open(csv_path, "r", newline="", encoding="utf-8-sig") as handle:
            first_line = handle.readline().strip()

            if first_line.startswith("SchemaVersion;"):
                if first_line != schema_line:
                    raise RuntimeError(
                        f"Existing '{csv_path}' uses unsupported schema '{first_line}'."
                    )
            else:
                handle.seek(0)

            reader = csv.DictReader(handle, delimiter=';')

            existing_fieldnames = tuple(reader.fieldnames or ())

            if existing_fieldnames not in (legacy_fieldnames, stride_fieldnames, fieldnames):
                raise RuntimeError(
                    f"Existing '{csv_path}' does not use the current Animation.csv schema."
                )

            for existing_row in reader:
                animation = existing_row["Animation"].strip()

                if not animation:
                    raise RuntimeError(f"Existing '{csv_path}' contains an empty Animation name.")

                if animation in merged_rows:
                    raise RuntimeError(f"Animation '{animation}' has multiple rows in '{csv_path}'.")

                stride_scale_text = existing_row.get("StrideScale", "1.000").strip()

                try:
                    stride_scale = float(stride_scale_text)
                except ValueError as error:
                    raise RuntimeError(
                        f"Animation '{animation}' has invalid StrideScale "
                        f"'{stride_scale_text}' in '{csv_path}'."
                    ) from error

                if not math.isfinite(stride_scale) or stride_scale <= 0.0:
                    raise RuntimeError(
                        f"Animation '{animation}' has nonpositive StrideScale "
                        f"'{stride_scale_text}' in '{csv_path}'."
                    )

                existing_row["StrideScale"] = stride_scale_text
                existing_row.setdefault('AttackEventProgress', '-1')

                png_path = os.path.join(folder, animation + ".png")

                if os.path.isfile(png_path):
                    merged_rows[animation] = existing_row

    exported_collider_radius = str(next(iter(collider_values)))

    for existing_row in merged_rows.values():
        existing_row["ColliderRadius"] = exported_collider_radius

    for row in rows:
        existing_row = merged_rows.get(row["animation"])
        stride_scale = existing_row["StrideScale"] if existing_row else "1.000"
        event = row.get('attack_event_progress', -1.0)
        # Existing characters have migrated timing but no Blender marker yet.
        # Preserve it until the artist explicitly authors a replacement marker.
        if event < 0 and existing_row:
            event = float(existing_row.get('AttackEventProgress', '-1'))
        if not math.isfinite(event) or (event != -1 and not 0 <= event < 1):
            raise RuntimeError(f"Invalid AttackEventProgress for {row['animation']}.")
        merged_rows[row["animation"]] = {
            "Animation": row["animation"],
            "Duration": f"{row['duration']:.3f}",
            "Playback": row["playback"],
            "CellWidth": str(row["cell_width"]),
            "CellHeight": str(row["cell_height"]),
            "PivotX": str(row["pivot_x"]),
            "PivotY": str(row["pivot_y"]),
            "ColliderRadius": str(row["collider_radius"]),
            "DistancePerCycle": (
                f"{row['distance_per_cycle']:.3f}"
                if row["distance_per_cycle"] > 0.0
                else "0"
            ),
            "StrideScale": stride_scale,
            "AttackEventProgress": f"{event:.9f}",
        }

    for filename in os.listdir(folder):
        if not filename.lower().endswith(".png"):
            continue

        animation = os.path.splitext(filename)[0]

        if animation not in merged_rows:
            raise RuntimeError(
                f"Animation PNG '{filename}' has no existing or newly exported CSV row."
            )

    game_action_order = {
        action_name: index
        for index, (action_name, label) in enumerate(animation_sets.GAME_ACTIONS)
    }
    ordered_rows = sorted(
        merged_rows.values(),
        key=lambda row: (
            game_action_order.get(row["Animation"], len(game_action_order)),
            row["Animation"].lower(),
        )
    )
    temporary_csv_path = csv_path + ".tmp"

    with open(temporary_csv_path, "w", newline="", encoding="utf-8") as handle:
        handle.write(schema_line + '\n')
        writer = csv.DictWriter(
            handle, fieldnames=fieldnames, delimiter=';', lineterminator='\n'
        )
        writer.writeheader()

        writer.writerows(ordered_rows)

    os.replace(temporary_csv_path, csv_path)

    return csv_path


def validate_staged_unit_export(unit_folder, icon_path):
    unit_name = os.path.basename(os.path.normpath(unit_folder))
    csv_path = os.path.join(unit_folder, f"Animation_{unit_name}.csv")

    if not os.path.isfile(csv_path):
        raise RuntimeError(f"Staged export is missing '{csv_path}'.")

    fieldnames = (
        "Animation", "Duration", "Playback", "CellWidth", "CellHeight",
        "PivotX", "PivotY", "ColliderRadius", "DistancePerCycle",
        "StrideScale", "AttackEventProgress",
    )

    with open(csv_path, "r", newline="", encoding="utf-8-sig") as handle:
        if handle.readline().strip() != "SchemaVersion;1":
            raise RuntimeError(f"Staged '{csv_path}' does not use SchemaVersion;1.")

        reader = csv.DictReader(handle, delimiter=';')

        if tuple(reader.fieldnames or ()) != fieldnames:
            raise RuntimeError(f"Staged '{csv_path}' has an invalid header.")

        rows = list(reader)

    if not rows:
        raise RuntimeError(f"Staged '{csv_path}' contains no animations.")

    expected_pngs = set()
    idle_dimensions = None

    for row in rows:
        animation = row["Animation"].strip()

        if not animation:
            raise RuntimeError(f"Staged '{csv_path}' contains an empty animation name.")

        try:
            cell_width = int(row["CellWidth"])
            cell_height = int(row["CellHeight"])
        except ValueError as error:
            raise RuntimeError(
                f"Staged animation '{animation}' has invalid cell dimensions."
            ) from error

        if cell_width <= 0 or cell_height <= 0:
            raise RuntimeError(
                f"Staged animation '{animation}' has nonpositive cell dimensions."
            )

        if animation == "Idle":
            idle_dimensions = (cell_width, cell_height)

        png_name = animation + ".png"
        png_path = os.path.join(unit_folder, png_name)
        expected_pngs.add(png_name)

        if not os.path.isfile(png_path):
            raise RuntimeError(f"Staged animation '{animation}' has no PNG.")

        image = bpy.data.images.load(png_path, check_existing=False)

        try:
            width, height = int(image.size[0]), int(image.size[1])
        finally:
            bpy.data.images.remove(image)

        if width <= 0 or width % cell_width != 0:
            raise RuntimeError(
                f"Staged animation '{animation}' width {width} is not a positive "
                f"multiple of CellWidth {cell_width}."
            )

        expected_height = len(DIRECTION_NAMES) * cell_height

        if height != expected_height:
            raise RuntimeError(
                f"Staged animation '{animation}' height {height} does not contain "
                f"{len(DIRECTION_NAMES)} directions of CellHeight {cell_height}."
            )

    actual_pngs = {
        filename
        for filename in os.listdir(unit_folder)
        if filename.lower().endswith(".png")
    }

    if actual_pngs != expected_pngs:
        missing = sorted(expected_pngs - actual_pngs)
        unexpected = sorted(actual_pngs - expected_pngs)
        raise RuntimeError(
            f"Staged unit PNG set does not match its CSV; "
            f"missing={missing}, unexpected={unexpected}."
        )

    if not os.path.isfile(icon_path):
        raise RuntimeError(f"Staged unit icon is missing: '{icon_path}'.")

    icon = bpy.data.images.load(icon_path, check_existing=False)

    try:
        icon_width, icon_height = int(icon.size[0]), int(icon.size[1])
    finally:
        bpy.data.images.remove(icon)

    if icon_width <= 0 or icon_height <= 0:
        raise RuntimeError(f"Staged unit icon '{icon_path}' is empty.")

    if idle_dimensions is None:
        raise RuntimeError("Staged unit export has no Idle animation for its icon.")

    if (icon_width, icon_height) != idle_dimensions:
        raise RuntimeError(
            f"Staged icon is {icon_width}x{icon_height}; expected Idle cell "
            f"{idle_dimensions[0]}x{idle_dimensions[1]}."
        )


def commit_staged_unit_export(transaction_root, staged_folder, final_folder, staged_icon, final_icon):
    previous_folder = os.path.join(transaction_root, "previous_unit")
    previous_icon = os.path.join(transaction_root, "previous_icon.png")
    moved_previous_folder = False
    moved_previous_icon = False
    installed_folder = False
    installed_icon = False

    try:
        if os.path.exists(final_folder):
            os.replace(final_folder, previous_folder)
            moved_previous_folder = True

        if os.path.exists(final_icon):
            os.replace(final_icon, previous_icon)
            moved_previous_icon = True

        os.replace(staged_folder, final_folder)
        installed_folder = True
        os.replace(staged_icon, final_icon)
        installed_icon = True

    except Exception:
        if installed_icon and os.path.exists(final_icon):
            os.remove(final_icon)

        if moved_previous_icon and os.path.exists(previous_icon):
            os.replace(previous_icon, final_icon)

        if installed_folder and os.path.exists(final_folder):
            shutil.rmtree(final_folder)

        if moved_previous_folder and os.path.exists(previous_folder):
            os.replace(previous_folder, final_folder)

        raise


def _render_selected_sprite_sheets_transaction_body():
    target = (
        rig.get_target()
    )

    actions = (
        get_selected_generated_actions()
    )

    scene = (
        bpy.context.scene
    )

    settings = (
        get_render_settings(
            scene
        )
    )

    playback_by_action = {}
    speed_by_action = {}
    playback_errors = []

    for action in actions:
        mapping = animation_sets.get_mapping(scene, action.name)
        if action.name in attack_metadata.ATTACK_ACTIONS and (
            not mapping or mapping.attack_event_frame < 0
        ):
            playback_errors.append(
                f"{action.name}: Attack Event Frame is required. Preview the "
                "animation at its contact/release frame and click "
                "'Use Current Frame'."
            )
        elif (
            mapping
            and mapping.attack_event_frame >= 0
            and not action.frame_range[0]
            <= mapping.attack_event_frame
            <= action.frame_range[1]
        ):
            playback_errors.append(
                f"{action.name}: Attack Event Frame is outside the animation timeline."
            )
        try:
            playback_by_action[action.name] = resolve_playback(
                mapping, action
            )
        except RuntimeError as error:
            playback_errors.append(str(error))

        speed = float(mapping.animation_speed) if mapping else defaults.ANIMATION_SPEED

        if speed <= 0.0:
            playback_errors.append(
                f"Animation '{action.name}' has a non-positive Speed."
            )
        else:
            speed_by_action[action.name] = speed

    if playback_errors:
        raise RuntimeError("\n".join(playback_errors))

    if settings.frame_step < 1:
        raise RuntimeError(
            "Frame Step must be at least 1."
        )

    if settings.locomotion_frame_step < 1:
        raise RuntimeError(
            "Walk / Run Frame Step must be at least 1."
        )

    if not target.animation_data:
        target.animation_data_create()

    #
    # All meshes rendered into the sprite.
    #
    # This deliberately includes equipment.
    #
    source_meshes = (
        get_character_meshes(
            target
        )
    )

    #
    # Only deforming character body meshes used to establish canonical
    # sprite scale and camera placement.
    #
    body_meshes = (
        get_character_body_meshes(
            target
        )
    )

    #
    # Calculate the canonical framing ONCE for this complete batch.
    #
    # No Action has any influence on these values.
    #
    (
        canonical_character_height,
        canonical_character_center,
        feet_world,
        _rest_body_points,
    ) = get_canonical_character_framing(
        target,
        body_meshes
    )

    print()

    print(
        f"Canonical body height: "
        f"{canonical_character_height:.6f} world units"
    )

    print(
        f"Canonical body center: "
        f"("
        f"{canonical_character_center.x:.6f}, "
        f"{canonical_character_center.y:.6f}, "
        f"{canonical_character_center.z:.6f}"
        f")"
    )

    print(
        f"Canonical sprite height: "
        f"{settings.character_pixel_height} px"
    )

    pixels_per_world = (
        float(settings.character_pixel_height)
        / float(canonical_character_height)
    )

    collider_radius = int(round(
        float(settings.character_pixel_height)
        * float(settings.collider_radius_ratio)
    ))

    if collider_radius <= 0:
        raise RuntimeError("Calculated ColliderRadius is not positive.")

    if float(scene.render.fps_base) <= 0.0:
        raise RuntimeError("Blender FPS Base must be positive.")

    effective_fps = float(scene.render.fps) / float(scene.render.fps_base)

    if effective_fps <= 0.0:
        raise RuntimeError("Blender FPS must be positive.")
    original_action = (
        target.animation_data.action
    )

    original_frame = (
        scene.frame_current
    )

    original_rotation = (
        target.rotation_euler.copy()
    )

    reference_camera = None

    try:
        (
            reference_camera,
            _reference_sheet_width,
            _reference_sheet_height,
        ) = create_render_camera(
            1,
            canonical_character_height,
            canonical_character_center,
            settings.cell_width,
            settings.cell_height
        )

        ground_pivot_y_adjustment = (
            get_stable_ground_pivot_adjustment(
                target,
                actions,
                reference_camera,
                feet_world,
                pixels_per_world
            )
        )

    finally:
        delete_render_camera(
            reference_camera
        )

    original_camera = (
        scene.camera
    )

    original_filepath = (
        scene.render.filepath
    )

    original_engine = (
        scene.render.engine
    )

    original_resolution_x = (
        scene.render.resolution_x
    )

    original_resolution_y = (
        scene.render.resolution_y
    )

    original_resolution_percentage = (
        scene.render.resolution_percentage
    )

    original_film_transparent = (
        scene.render.film_transparent
    )

    original_world = (
        scene.world
    )

    original_world_color = (
        None
    )

    original_world_strength = (
        None
    )

    if (
        original_world
        and original_world.use_nodes
    ):
        background = (
            original_world.node_tree.nodes.get(
                "Background"
            )
        )

        if background:
            original_world_color = tuple(
                background.inputs[
                    "Color"
                ].default_value
            )

            original_world_strength = (
                background.inputs[
                    "Strength"
                ].default_value
            )

    original_light_states = []
    results = []

    try:
        original_light_states = (
            hide_existing_scene_lights()
        )

        configure_world(
            scene
        )

        for (
            index,
            action
        ) in enumerate(
            actions,
            1
        ):
            print()

            print(
                f"[Sprite Render "
                f"{index}/{len(actions)}] "
                f"{action.name}"
            )

            distance_per_cycle, locomotion_warnings = analyze_locomotion_distance(
                target,
                action,
                canonical_character_height,
                pixels_per_world
            )

            action_frame_step = get_action_frame_step(settings, action)
            base_duration = float(action_frame_step) / effective_fps

            if base_duration <= 0.0:
                raise RuntimeError(
                    f"'{action.name}' has a nonpositive exported frame Duration."
                )

            row = render_action_sheet(
                target,
                action,
                original_rotation,
                source_meshes,
                canonical_character_height,
                canonical_character_center,
                feet_world,
                ground_pivot_y_adjustment
            )

            row["duration"] = base_duration / speed_by_action[action.name]
            row["frame_step"] = action_frame_step
            row["speed"] = speed_by_action[action.name]
            row["playback"] = playback_by_action[action.name]
            row["collider_radius"] = collider_radius
            row["distance_per_cycle"] = distance_per_cycle
            row["warnings"].extend(locomotion_warnings)
            mapping = animation_sets.get_mapping(scene, action.name)
            row['attack_event_progress'] = attack_metadata.event_progress(
                mapping.attack_event_frame if mapping else -1,
                int(round(action.frame_range[0])), action_frame_step, row['frame_count']
            )
            if action.name in attack_metadata.ATTACK_ACTIONS and row['attack_event_progress'] < 0:
                row['warnings'].append('Attack event not configured; set Attack Event Frame before using this clip for combat.')
            results.append(row)

            if row["animation"] == "Idle":
                icon_path = export_unit_icon(
                    row["output_path"],
                    row["frame_count"],
                    row["cell_width"],
                    row["cell_height"]
                )
                print(f"  Icon -> {icon_path}")

            print(
                f"  OK -> "
                f"{row['output_path']}"
            )

    finally:
        restore_scene_lights(
            original_light_states
        )

        target.animation_data.action = (
            original_action
        )

        target.rotation_euler = (
            original_rotation
        )

        scene.frame_set(
            original_frame
        )

        scene.camera = (
            original_camera
        )

        scene.render.filepath = (
            original_filepath
        )

        scene.render.engine = (
            original_engine
        )

        scene.render.resolution_x = (
            original_resolution_x
        )

        scene.render.resolution_y = (
            original_resolution_y
        )

        scene.render.resolution_percentage = (
            original_resolution_percentage
        )

        scene.render.film_transparent = (
            original_film_transparent
        )

        if original_world:
            scene.world = (
                original_world
            )

            if original_world.use_nodes:
                background = (
                    original_world.node_tree.nodes.get(
                        "Background"
                    )
                )

                if background:
                    if (
                        original_world_color
                        is not None
                    ):
                        background.inputs[
                            "Color"
                        ].default_value = (
                            original_world_color
                        )

                    if (
                        original_world_strength
                        is not None
                    ):
                        background.inputs[
                            "Strength"
                        ].default_value = (
                            original_world_strength
                        )

        bpy.context.view_layer.update()

    csv_path = write_animation_csv(get_sprite_output_folder(), results)

    all_warnings = []

    print()
    print("========================================")
    print("UNIT SPRITE EXPORT SUMMARY")
    print("========================================")
    print(f"Animations: {len(results)}")
    print(f"Render height: {settings.character_pixel_height} px")

    for row in results:
        print(
            f"  {row['animation']}: "
            f"cell={row['cell_width']}x{row['cell_height']}, "
            f"pivot=({row['pivot_x']},{row['pivot_y']}), "
            f"step={row['frame_step']}, speed={row['speed']:.2f}, "
            f"duration={row['duration']:.3f}"
            f", distance/cycle={row['distance_per_cycle']:.3f} px"
        )
        all_warnings.extend(
            f"{row['animation']}: {warning}" for warning in row["warnings"]
        )

    print("Collider center: derive from Pivot and ColliderRadius")
    print(f"Collider radius: {collider_radius}")
    print(f"CSV: {csv_path}")

    if all_warnings:
        print("Warnings:")
        for warning in all_warnings:
            print(f"  - {warning}")
    else:
        print("Warnings: none")

    print("========================================")
    return results


def render_selected_sprite_sheets():
    global _sprite_output_folder_override
    global _unit_icon_output_path_override

    final_folder = get_sprite_output_folder(create=False)
    unit_name = os.path.basename(os.path.normpath(final_folder))
    final_icon = get_unit_icon_path(unit_name, create=False)
    os.makedirs(os.path.dirname(final_folder), exist_ok=True)
    transaction_root = tempfile.mkdtemp(
        prefix=f".{unit_name}.export-",
        dir=os.path.dirname(final_folder)
    )
    staged_folder = os.path.join(transaction_root, unit_name)
    staged_icon = os.path.join(transaction_root, unit_name + ".icon.png")

    try:
        if os.path.isdir(final_folder):
            shutil.copytree(final_folder, staged_folder)
        else:
            os.makedirs(staged_folder)

        if os.path.isfile(final_icon):
            shutil.copy2(final_icon, staged_icon)

        _sprite_output_folder_override = staged_folder
        _unit_icon_output_path_override = staged_icon
        results = _render_selected_sprite_sheets_transaction_body()
        validate_staged_unit_export(staged_folder, staged_icon)

        _sprite_output_folder_override = None
        _unit_icon_output_path_override = None
        os.makedirs(os.path.dirname(final_icon), exist_ok=True)
        commit_staged_unit_export(
            transaction_root,
            staged_folder,
            final_folder,
            staged_icon,
            final_icon
        )

        for row in results:
            row["output_path"] = os.path.join(
                final_folder, os.path.basename(row["output_path"])
            )

        print(f"Committed unit export -> {final_folder}")
        print(f"Committed unit icon -> {final_icon}")
        return results

    finally:
        _sprite_output_folder_override = None
        _unit_icon_output_path_override = None

        if os.path.isdir(transaction_root):
            try:
                shutil.rmtree(transaction_root)
            except OSError as error:
                print(f"Warning: could not remove export staging folder: {error}")


class JOHAN_PG_sprite_settings(
    bpy.types.PropertyGroup
):
    atlas_group: bpy.props.StringProperty(
        name="Atlas Group",
        description=(
            "Physical atlas group folder. This does not become part of the "
            "unit's logical asset identity"
        ),
        default=defaults.SPRITE_ATLAS_GROUP
    )

    sprite_output_folder: bpy.props.StringProperty(
        name="Sprite Output Folder",
        description=(
            "Root folder containing atlas-group folders and exported units"
        ),
        default=defaults.SPRITE_OUTPUT_FOLDER,
        subtype='DIR_PATH'
    )

    cell_width: bpy.props.IntProperty(
        name="Cell Width",
        default=defaults.CELL_WIDTH,
        min=16,
        max=1024
    )

    cell_height: bpy.props.IntProperty(
        name="Cell Height",
        default=defaults.CELL_HEIGHT,
        min=16,
        max=1024
    )

    character_pixel_height: bpy.props.IntProperty(
        name="Character Height",
        default=defaults.CHARACTER_PIXEL_HEIGHT,
        min=8,
        max=1024
    )

    collider_radius_ratio: bpy.props.FloatProperty(
        name="Collider Radius Ratio",
        description=(
            "Default collider radius as a fraction of Character Height"
        ),
        default=defaults.COLLIDER_RADIUS_RATIO,
        min=0.001,
        max=2.0,
        precision=4
    )

    frame_step: bpy.props.IntProperty(
        name="Frame Step",
        default=defaults.FRAME_STEP,
        min=1,
        max=60
    )

    locomotion_frame_step: bpy.props.IntProperty(
        name="Walk / Run Frame Step",
        description=(
            "Frame sampling interval used only by Walk and Run sprite sheets"
        ),
        default=defaults.LOCOMOTION_FRAME_STEP,
        min=1,
        max=60
    )

    camera_elevation_degrees: bpy.props.FloatProperty(
        name="Camera Elevation",
        default=defaults.CAMERA_ELEVATION_DEGREES,
        min=0.0,
        max=89.0
    )

    direction_offset_degrees: bpy.props.FloatProperty(
        name="Direction Offset",
        default=defaults.DIRECTION_OFFSET_DEGREES,
        min=-180.0,
        max=180.0
    )

    vertical_aim_offset: bpy.props.FloatProperty(
        name="Vertical Aim Offset",
        default=defaults.VERTICAL_AIM_OFFSET
    )

    light_strength: bpy.props.FloatProperty(
        name="Light Strength",
        default=defaults.LIGHT_STRENGTH,
        min=0.0,
        max=10000.0
    )

    world_strength: bpy.props.FloatProperty(
        name="World Strength",
        default=defaults.WORLD_STRENGTH,
        min=0.0,
        max=5.0
    )

    lighting_contrast: bpy.props.FloatProperty(
        name="Lighting Contrast",
        description=(
            "Controls directional lighting contrast. "
            "0 is flat and evenly lit, 1 is strongly directional."
        ),
        default=defaults.LIGHTING_CONTRAST,
        min=0.0,
        max=1.0
    )


class JOHAN_OT_render_sprite_sheets(
    bpy.types.Operator
):
    bl_idname = (
        "johan.render_sprite_sheets"
    )

    bl_label = (
        "Render Selected 8-Direction Sprite Sheets"
    )

    bl_description = (
        "Render selected animations as one static "
        "8-direction sprite sheet each"
    )

    def execute(
        self,
        context
    ):
        try:
            results = (
                render_selected_sprite_sheets()
            )

        except Exception as e:
            print()

            print(
                "========================================"
            )

            print(
                "SPRITE RENDER FAILED"
            )

            print(
                "========================================"
            )

            print(
                str(e)
            )

            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            f"Rendered {len(results)} "
            f"selected sprite sheet(s)."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_export_projectile_sockets(bpy.types.Operator):
    bl_idname = "johan.export_projectile_sockets"
    bl_label = "Export Projectile Sockets"
    bl_description = (
        "Export projectile origin and direction metadata for selected "
        "animations without rendering sprite sheets"
    )

    def execute(self, context):
        try:
            path, row_count = export_projectile_sockets()
        except Exception as error:
            import traceback
            print("Projectile socket export failed:")
            traceback.print_exc()
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        self.report(
            {'INFO'},
            f"Exported {row_count} projectile socket rows to {path}."
        )
        return {'FINISHED'}


classes = (
    JOHAN_PG_sprite_settings,
    JOHAN_OT_render_sprite_sheets,
    JOHAN_OT_export_projectile_sockets,
)


def register():
    for cls in classes:
        bpy.utils.register_class(
            cls
        )

    bpy.types.Scene.johan_sprite_settings = (
        bpy.props.PointerProperty(
            type=JOHAN_PG_sprite_settings
        )
    )


def unregister():
    del bpy.types.Scene.johan_sprite_settings

    for cls in reversed(
        classes
    ):
        bpy.utils.unregister_class(
            cls
        )
