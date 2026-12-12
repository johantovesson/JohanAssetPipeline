import bpy
import os
import re

from bpy.app.handlers import persistent

from . import defaults
from . import paths
from . import attack_metadata
from . import rig


GAME_ACTIONS = (
    ("Idle", "Idle"),
    ("Walk", "Walk"),
    ("Run", "Run"),
    ("Attack1", "Attack 1"),
    ("Attack2", "Attack 2"),
    ("Attack3", "Attack 3"),
    ("Hit", "Hit"),
    ("Death", "Death"),
    ("Cast", "Cast"),
    ("Special", "Special"),
)


AUTO_MAP_HINTS = {
    "Idle": (
        ("idle", 100),
        ("stand", 70),
    ),

    "Walk": (
        ("walk", 100),
    ),

    "Run": (
        ("run", 100),
        ("jog", 80),
    ),

    "Attack1": (
        ("attack", 100),
        ("slash", 90),
        ("swing", 80),
        ("strike", 80),
    ),

    "Attack2": (
        ("attack fast", 120),
        ("fast attack", 120),
        ("quick attack", 110),
        ("slash fast", 100),
        ("attack", 50),
    ),

    "Attack3": (
        ("attack strong", 120),
        ("strong attack", 120),
        ("heavy attack", 110),
        ("power attack", 110),
        ("attack", 50),
    ),

    "Hit": (
        ("hit", 100),
        ("impact", 80),
        ("damage", 70),
    ),

    "Death": (
        ("death", 100),
        ("die", 100),
        ("dying", 90),
    ),

    "Cast": (
        ("cast", 100),
        ("spell", 80),
    ),

    "Special": (
        ("special", 100),
    ),
}


_picker_items = []
_suspend_release_preview = False


def update_release_preview(self, context):
    if _suspend_release_preview:
        return
    if not context or not context.scene:
        return

    if not getattr(context.scene, "johan_release_preview", False):
        return

    try:
        from . import release_effects
        release_effects.refresh_preview_for_frame(context.scene)
    except Exception as error:
        print("Johan release preview update:", str(error))


def update_animation_speed(self, context):
    self.animation_speed_initialized = True


def get_default_animation_speed(action_name):
    if action_name.lower().startswith("attack"):
        return defaults.ATTACK_ANIMATION_SPEED

    return defaults.ANIMATION_SPEED


class JOHAN_PG_animation_item(
    bpy.types.PropertyGroup
):
    name: bpy.props.StringProperty()
    relative_path: bpy.props.StringProperty()
    folder: bpy.props.StringProperty()


class JOHAN_PG_animation_mapping(
    bpy.types.PropertyGroup
):
    action_name: bpy.props.StringProperty()
    display_name: bpy.props.StringProperty()

    enabled: bpy.props.BoolProperty(
        name="Render",
        default=defaults.ANIMATION_RENDER_ENABLED
    )

    trail_enabled: bpy.props.BoolProperty(
        name="Trail Right",
        description="Render a swept trail from the right-hand weapon",
        default=defaults.TRAIL_ENABLED,
        update=update_release_preview
    )

    left_trail_enabled: bpy.props.BoolProperty(
        name="Trail Left",
        description="Render a swept trail from the left-hand weapon",
        default=False,
        update=update_release_preview
    )

    trail_emit_light: bpy.props.BoolProperty(
        name="Trail Light",
        description="Let the weapon trail cast light onto the character",
        default=True,
        update=update_release_preview
    )

    trail_color: bpy.props.FloatVectorProperty(
        name="Trail Color",
        description="Color and opacity of the generated weapon trail",
        subtype='COLOR',
        size=4,
        min=0.0,
        max=1.0,
        default=defaults.TRAIL_COLOR,
        update=update_release_preview
    )

    trail_fade_length: bpy.props.IntProperty(
        name="Fade",
        description="Trail history length in animation frames",
        default=defaults.TRAIL_FADE_LENGTH,
        min=1,
        max=120,
        update=update_release_preview
    )

    trail_start_frame: bpy.props.IntProperty(
        name="Start Frame",
        description="First animation frame on which the trail is active",
        default=defaults.TRAIL_START_FRAME,
        min=0,
        max=100000,
        update=update_release_preview
    )

    trail_duration: bpy.props.IntProperty(
        name="Duration",
        description=(
            "Number of frames that emit new trail geometry; after this the "
            "trail fades away; 0 emits through the action end"
        ),
        default=defaults.TRAIL_DURATION,
        min=0,
        max=100000,
        update=update_release_preview
    )

    trail_core_brightness: bpy.props.FloatProperty(
        name="Core Brightness",
        description="Brightness of the white-hot center of the trail",
        default=defaults.TRAIL_CORE_BRIGHTNESS,
        min=1.0,
        max=20.0,
        update=update_release_preview
    )

    trail_edge_softness: bpy.props.FloatProperty(
        name="Edge Softness",
        description="Width and transparency of the colored outer glow",
        default=defaults.TRAIL_EDGE_SOFTNESS,
        min=0.0,
        max=1.0,
        update=update_release_preview
    )

    trail_noise: bpy.props.FloatProperty(
        name="Noise / Breakup",
        description="Procedural silhouette and opacity breakup",
        default=defaults.TRAIL_NOISE,
        min=0.0,
        max=1.0,
        update=update_release_preview
    )

    trail_shader_mode: bpy.props.EnumProperty(
        name="Shader",
        items=(
            ('PROCEDURAL', "Standard", "Use the standard generated slash material"),
            ('CUSTOM', "Custom", "Use a custom Blender material"),
        ),
        default=defaults.TRAIL_SHADER_MODE,
        update=update_release_preview
    )

    trail_custom_material: bpy.props.PointerProperty(
        name="Material",
        description="Custom material used by this animation's melee trail",
        type=bpy.types.Material,
        update=update_release_preview
    )

    release_effect_enabled: bpy.props.BoolProperty(
        name="Release Effect",
        description="Render a projectile or magic launch effect",
        default=defaults.RELEASE_EFFECT_ENABLED,
        update=update_release_preview
    )

    release_effect_shape: bpy.props.EnumProperty(
        name="Shape",
        items=(
            ('DISK', "Disk", "Circular bow or magic release flash"),
            ('CONE', "Cone", "Directional magic release flare"),
            ('FIREBALL', "Fireball Cue", "Fireball launch flash, jet and sparks"),
            ('ARC', "Arc", "Four-marker curved ribbon effect"),
        ),
        default=defaults.RELEASE_EFFECT_SHAPE,
        update=update_release_preview
    )

    release_emit_light: bpy.props.BoolProperty(
        name="Emit Light",
        description="Let this effect cast light onto the character",
        default=True,
        update=update_release_preview
    )

    release_cone_reversed: bpy.props.BoolProperty(
        name="Reverse Cone",
        description="Place the wide end at the origin and taper forward",
        default=defaults.RELEASE_CONE_REVERSED,
        update=update_release_preview
    )

    release_effect_frame: bpy.props.IntProperty(
        name="Release Frame",
        default=defaults.RELEASE_EFFECT_FRAME,
        min=-10000,
        max=10000,
        update=update_release_preview
    )

    release_effect_duration: bpy.props.IntProperty(
        name="Duration",
        description="Duration in actual Blender animation frames",
        default=defaults.RELEASE_EFFECT_DURATION,
        min=1,
        max=120,
        update=update_release_preview
    )

    release_effect_color: bpy.props.FloatVectorProperty(
        name="Color",
        subtype='COLOR',
        size=4,
        min=0.0,
        max=1.0,
        default=defaults.RELEASE_EFFECT_COLOR,
        update=update_release_preview
    )

    release_effect_brightness: bpy.props.FloatProperty(
        name="Brightness",
        default=defaults.RELEASE_EFFECT_BRIGHTNESS,
        min=1.0,
        max=30.0,
        update=update_release_preview
    )

    release_arc_thickness: bpy.props.FloatProperty(
        name="Arc Thickness",
        description="World-space depth of the Arc ribbon",
        default=defaults.RELEASE_ARC_THICKNESS,
        min=0.0,
        max=2.0,
        update=update_release_preview
    )

    release_effect_size: bpy.props.FloatProperty(
        name="Disk Size",
        description="World-space radius of a Disk release effect",
        default=defaults.RELEASE_EFFECT_SIZE,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    release_effect_size_start: bpy.props.FloatProperty(
        name="Orb Start",
        default=defaults.RELEASE_EFFECT_SIZE_START,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    release_effect_size_end: bpy.props.FloatProperty(
        name="Orb End",
        default=defaults.RELEASE_EFFECT_SIZE_END,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    release_cone_length: bpy.props.FloatProperty(
        name="Cone Length",
        description="Distance from the cone origin to its forward end",
        default=defaults.RELEASE_CONE_LENGTH,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    release_cone_length_start: bpy.props.FloatProperty(
        name="Length Start",
        default=defaults.RELEASE_CONE_LENGTH_START,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    release_cone_length_end: bpy.props.FloatProperty(
        name="Length End",
        default=defaults.RELEASE_CONE_LENGTH_END,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    release_effect_peak: bpy.props.FloatProperty(
        name="Peak",
        description="Position in the effect duration where maximum size is reached",
        subtype='FACTOR',
        default=defaults.RELEASE_EFFECT_PEAK,
        min=0.0,
        max=1.0,
        update=update_release_preview
    )

    release_cone_radius: bpy.props.FloatProperty(
        name="Start Radius",
        description="Radius at the broad end of the cone profile",
        default=defaults.RELEASE_CONE_RADIUS,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    release_cone_radius_2: bpy.props.FloatProperty(
        name="End Radius",
        description="Radius at the narrow end of the cone profile",
        default=defaults.RELEASE_CONE_RADIUS_2,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    release_cone_curve: bpy.props.FloatProperty(
        name="Curve",
        description=(
            "1 is a regular cone, below 1 narrows early, "
            "above 1 bulges before tapering"
        ),
        default=defaults.RELEASE_CONE_CURVE,
        min=0.1,
        max=3.0,
        update=update_release_preview
    )

    release_cone_base_roundness: bpy.props.FloatProperty(
        name="Shoulder Smoothness",
        description="Smooth how gradually the taper leaves the flat base",
        default=defaults.RELEASE_CONE_SHOULDER_SMOOTHNESS,
        min=0.0,
        max=1.0,
        update=update_release_preview
    )

    release_shader_mode: bpy.props.EnumProperty(
        name="Shader",
        items=(
            ('PROCEDURAL', "Procedural", "Use the generated release shader"),
            ('CUSTOM', "Custom", "Use a custom Blender material"),
        ),
        default=defaults.RELEASE_SHADER_MODE,
        update=update_release_preview
    )

    release_custom_material: bpy.props.PointerProperty(
        name="Material",
        description="Custom material used for preview and sprite rendering",
        type=bpy.types.Material,
        update=update_release_preview
    )

    release_energy_palette: bpy.props.EnumProperty(
        name="Palette",
        items=(
            ('FIRE', "Fire", "Yellow core, orange body and deep red edge"),
            ('ICE', "Ice", "White-cyan core and deep blue edge"),
            ('LIGHTNING', "Lightning", "White-blue electrical energy"),
            ('ARCANE', "Arcane", "Pink-purple magical energy"),
            ('AUTO', "From Color", "Derive all shades from the selected color"),
        ),
        default=defaults.RELEASE_ENERGY_PALETTE,
        update=update_release_preview
    )

    left_release_effect_enabled: bpy.props.BoolProperty(
        name="Left Release Effect",
        default=False,
        update=update_release_preview
    )

    left_release_effect_shape: bpy.props.EnumProperty(
        name="Shape",
        items=(
            ('DISK', "Disk", "Circular bow or magic release flash"),
            ('CONE', "Cone", "Directional magic release flare"),
            ('FIREBALL', "Fireball Cue", "Fireball launch flash, jet and sparks"),
            ('ARC', "Arc", "Four-marker curved ribbon effect"),
        ),
        default=defaults.RELEASE_EFFECT_SHAPE,
        update=update_release_preview
    )

    left_release_emit_light: bpy.props.BoolProperty(
        name="Emit Light",
        description="Let this effect cast light onto the character",
        default=True,
        update=update_release_preview
    )

    left_release_cone_reversed: bpy.props.BoolProperty(
        name="Reverse Cone",
        default=defaults.RELEASE_CONE_REVERSED,
        update=update_release_preview
    )

    left_release_effect_frame: bpy.props.IntProperty(
        name="Release Frame",
        default=defaults.RELEASE_EFFECT_FRAME,
        min=-10000,
        max=10000,
        update=update_release_preview
    )

    left_release_effect_duration: bpy.props.IntProperty(
        name="Duration",
        default=defaults.RELEASE_EFFECT_DURATION,
        min=1,
        max=120,
        update=update_release_preview
    )

    left_release_effect_color: bpy.props.FloatVectorProperty(
        name="Color",
        subtype='COLOR',
        size=4,
        min=0.0,
        max=1.0,
        default=defaults.RELEASE_EFFECT_COLOR,
        update=update_release_preview
    )

    left_release_effect_brightness: bpy.props.FloatProperty(
        name="Brightness",
        default=defaults.RELEASE_EFFECT_BRIGHTNESS,
        min=1.0,
        max=30.0,
        update=update_release_preview
    )

    left_release_arc_thickness: bpy.props.FloatProperty(
        name="Arc Thickness",
        description="World-space depth of the Arc ribbon",
        default=defaults.RELEASE_ARC_THICKNESS,
        min=0.0,
        max=2.0,
        update=update_release_preview
    )

    left_release_effect_size: bpy.props.FloatProperty(
        name="Disk Size",
        default=defaults.RELEASE_EFFECT_SIZE,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    left_release_effect_size_start: bpy.props.FloatProperty(
        name="Orb Start",
        default=defaults.RELEASE_EFFECT_SIZE_START,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    left_release_effect_size_end: bpy.props.FloatProperty(
        name="Orb End",
        default=defaults.RELEASE_EFFECT_SIZE_END,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    left_release_cone_length: bpy.props.FloatProperty(
        name="Cone Length",
        default=defaults.RELEASE_CONE_LENGTH,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    left_release_cone_length_start: bpy.props.FloatProperty(
        name="Length Start",
        default=defaults.RELEASE_CONE_LENGTH_START,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    left_release_cone_length_end: bpy.props.FloatProperty(
        name="Length End",
        default=defaults.RELEASE_CONE_LENGTH_END,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    left_release_effect_peak: bpy.props.FloatProperty(
        name="Peak",
        description="Position in the effect duration where maximum size is reached",
        subtype='FACTOR',
        default=defaults.RELEASE_EFFECT_PEAK,
        min=0.0,
        max=1.0,
        update=update_release_preview
    )

    left_release_cone_radius: bpy.props.FloatProperty(
        name="Start Radius",
        default=defaults.RELEASE_CONE_RADIUS,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    left_release_cone_radius_2: bpy.props.FloatProperty(
        name="End Radius",
        default=defaults.RELEASE_CONE_RADIUS_2,
        min=0.001,
        max=20.0,
        update=update_release_preview
    )

    left_release_cone_curve: bpy.props.FloatProperty(
        name="Curve",
        default=defaults.RELEASE_CONE_CURVE,
        min=0.1,
        max=3.0,
        update=update_release_preview
    )

    left_release_cone_base_roundness: bpy.props.FloatProperty(
        name="Shoulder Smoothness",
        default=defaults.RELEASE_CONE_SHOULDER_SMOOTHNESS,
        min=0.0,
        max=1.0,
        update=update_release_preview
    )

    left_release_shader_mode: bpy.props.EnumProperty(
        name="Shader",
        items=(
            ('PROCEDURAL', "Procedural", "Use the generated release shader"),
            ('CUSTOM', "Custom", "Use a custom Blender material"),
        ),
        default=defaults.RELEASE_SHADER_MODE,
        update=update_release_preview
    )

    left_release_custom_material: bpy.props.PointerProperty(
        name="Material",
        type=bpy.types.Material,
        update=update_release_preview
    )

    left_release_energy_palette: bpy.props.EnumProperty(
        name="Palette",
        items=(
            ('FIRE', "Fire", "Yellow core, orange body and deep red edge"),
            ('ICE', "Ice", "White-cyan core and deep blue edge"),
            ('LIGHTNING', "Lightning", "White-blue electrical energy"),
            ('ARCANE', "Arcane", "Pink-purple magical energy"),
            ('AUTO', "From Color", "Derive all shades from the selected color"),
        ),
        default=defaults.RELEASE_ENERGY_PALETTE,
        update=update_release_preview
    )

    #
    # IMPORTANT:
    #
    # This is deliberately a StringProperty rather than EnumProperty.
    #
    # Dynamic EnumProperty values are stored internally as integers and can
    # become invalid when the animation library changes between Blender
    # sessions.
    #
    source_path: bpy.props.StringProperty(
        name="Animation",
        default=defaults.ANIMATION_SOURCE_PATH,
        update=attack_metadata.on_source_changed
    )

    source_kind: bpy.props.EnumProperty(
        name="Source Type",
        items=(
            ('FILE', "Animation File", "Use an FBX or combined-animation file"),
            ('ACTION', "This File", "Use an Action stored in this Blender file"),
        ),
        default='FILE'
    )

    source_action: bpy.props.PointerProperty(
        name="Source Action",
        description="Original Action stored in this Blender file",
        type=bpy.types.Action
    )

    mirror_animation: bpy.props.BoolProperty(
        name="Mirror Left / Right",
        description="Swap the left and right sides of the built animation",
        default=False
    )

    reverse_animation: bpy.props.BoolProperty(
        name="Play Reverse",
        description="Build this animation with its motion played backwards",
        default=False
    )

    rotation_degrees: bpy.props.FloatProperty(
        name="Facing",
        description="Rotate the built animation around world vertical",
        default=0.0,
        min=0.0,
        max=360.0,
        precision=1
    )

    attack_event_frame: bpy.props.IntProperty(name='Attack Event Frame', description='Blender timeline contact/release frame; -1 means unconfigured', default=-1, min=-1)

    playback: bpy.props.EnumProperty(
        name="Playback",
        items=(
            ('AUTO', "Auto", "Use the game-animation default"),
            ('LOOP', "Loop", "Repeat continuously"),
            ('ONCE', "Once", "Play once and stop"),
            ('PINGPONG', "PingPong", "Alternate forward and backward"),
        ),
        default=defaults.ANIMATION_PLAYBACK
    )

    animation_speed: bpy.props.FloatProperty(
        name="Speed",
        description=(
            "Authored playback-speed multiplier used when calculating CSV Duration"
        ),
        default=defaults.ANIMATION_SPEED,
        min=0.05,
        max=10.0,
        precision=2,
        update=update_animation_speed
    )

    animation_speed_initialized: bpy.props.BoolProperty(
        default=False,
        options={'HIDDEN'}
    )


def normalize_match_name(text):
    text = text.lower()

    for char in (
        "_",
        "-",
        ".",
        "\\",
        "/",
        "(",
        ")",
        "[",
        "]",
    ):
        text = text.replace(
            char,
            " "
        )

    return " ".join(
        text.split()
    )


def scan_animation_library():
    root = paths.get_animations_folder()

    if (
        not root
        or not os.path.isdir(root)
    ):
        return []

    files = []

    for current_root, dirs, filenames in os.walk(root):
        dirs.sort(
            key=str.lower
        )

        for filename in sorted(
            filenames,
            key=str.lower
        ):
            lower_name = filename.lower()

            if not (
                lower_name.endswith(".fbx")
                or lower_name.endswith(".combo.json")
            ):
                continue

            fullpath = os.path.join(
                current_root,
                filename
            )

            relative_path = os.path.relpath(
                fullpath,
                root
            )

            folder = os.path.relpath(
                current_root,
                root
            )

            if folder == ".":
                folder = ""

            files.append((
                filename,
                relative_path,
                folder,
            ))

    return files


def get_local_action_target():
    target = bpy.data.objects.get(rig.ARMATURE_NAME)

    if target and target.type == 'ARMATURE':
        return target

    candidates = [
        obj
        for obj in bpy.data.objects
        if obj.type == 'ARMATURE' and rig.get_rig_type(obj) != rig.RIG_UNKNOWN
    ]

    return candidates[0] if len(candidates) == 1 else None


def get_action_bone_names(action):
    prefix = 'pose.bones["'
    names = set()
    curve_count = 0

    if not action or not hasattr(action, "layers"):
        return names, curve_count

    for layer in action.layers:
        for strip in layer.strips:
            if not hasattr(strip, "channelbags"):
                continue

            for channelbag in strip.channelbags:
                for fcurve in channelbag.fcurves:
                    curve_count += 1
                    path = fcurve.data_path

                    if path.startswith(prefix):
                        names.add(path[len(prefix):].split('"]', 1)[0])

    return names, curve_count


def get_local_source_actions():
    target = get_local_action_target()
    result = []

    for action in bpy.data.actions:
        if action.get("johan_generated_animation", False):
            continue

        if action.name.startswith("__JOHAN_TEMP__"):
            continue

        bone_names, curve_count = get_action_bone_names(action)

        if curve_count == 0 or not bone_names:
            continue

        if target and any(not target.data.bones.get(name) for name in bone_names):
            continue

        result.append(action)

    return sorted(result, key=lambda action: action.name.casefold())


def get_picker_items(
    self,
    context
):
    global _picker_items

    scene = (
        context.scene
        if context
        else bpy.context.scene
    )

    items = [
        (
            "__NONE__",
            "<Not Assigned>",
            "Clear this animation mapping",
        )
    ]

    if (
        scene
        and hasattr(
            scene,
            "johan_animation_items"
        )
    ):
        sorted_items = sorted(
            scene.johan_animation_items,
            key=lambda item: (
                item.folder.lower(),
                item.name.lower(),
                item.relative_path.lower(),
            )
        )

        for item in sorted_items:
            label = (
                item.name
            )

            if item.folder:
                label = (
                    f"{item.folder} / "
                    f"{item.name}"
                )

            items.append((
                "FILE::" + item.relative_path,
                "Files / " + label,
                item.relative_path,
            ))

    for action in get_local_source_actions():
        start = int(round(action.frame_range[0]))
        end = int(round(action.frame_range[1]))
        items.append((
            "ACTION::" + action.name,
            f"This File / {action.name} ({start}-{end})",
            f"Use Action '{action.name}' from this Blender file",
        ))

    #
    # Blender requires dynamic enum strings to remain alive while the enum
    # is in use.
    #
    _picker_items = items

    return _picker_items


def mappings_initialized(scene):
    if not scene:
        return False

    if not hasattr(
        scene,
        "johan_animation_mappings"
    ):
        return False

    if (
        len(scene.johan_animation_mappings)
        != len(GAME_ACTIONS)
    ):
        return False

    existing = {
        item.action_name
        for item in scene.johan_animation_mappings
    }

    for (
        action_name,
        display_name
    ) in GAME_ACTIONS:
        if action_name not in existing:
            return False

    return True


def get_old_mapping_values(scene):
    values = {}
    renamed_actions = {
        "Attack": "Attack1",
        "Attack_fast": "Attack2",
        "Attack_strong": "Attack3",
    }

    if not hasattr(
        scene,
        "johan_animation_mappings"
    ):
        return values

    for item in scene.johan_animation_mappings:
        source = ""

        #
        # New format.
        #
        try:
            source = item.source_path
        except Exception:
            source = ""

        action_name = renamed_actions.get(
            item.action_name,
            item.action_name,
        )

        values[
            action_name
        ] = (
            item.enabled,
            source,
            item.trail_enabled,
            tuple(item.trail_color),
            item.trail_fade_length,
            item.trail_core_brightness,
            item.trail_edge_softness,
            item.trail_noise,
            item.release_effect_enabled,
            item.release_effect_shape,
            item.release_cone_reversed,
            item.release_effect_frame,
            item.release_effect_duration,
            tuple(item.release_effect_color),
            item.release_effect_brightness,
            item.release_effect_size,
            item.release_cone_length,
            item.release_cone_radius,
            item.release_cone_radius_2,
            item.release_cone_curve,
            item.release_cone_base_roundness,
            item.release_shader_mode,
            item.release_custom_material,
            item.left_release_effect_enabled,
            item.left_release_effect_shape,
            item.left_release_cone_reversed,
            item.left_release_effect_frame,
            item.left_release_effect_duration,
            tuple(item.left_release_effect_color),
            item.left_release_effect_brightness,
            item.left_release_effect_size,
            item.left_release_cone_length,
            item.left_release_cone_radius,
            item.left_release_cone_radius_2,
            item.left_release_cone_curve,
            item.left_release_cone_base_roundness,
            item.left_release_shader_mode,
            item.left_release_custom_material,
            item.release_energy_palette,
            item.left_release_energy_palette,
            item.release_effect_size_start,
            item.release_effect_size_end,
            item.release_cone_length_start,
            item.release_cone_length_end,
            item.release_effect_peak,
            item.left_release_effect_size_start,
            item.left_release_effect_size_end,
            item.left_release_cone_length_start,
            item.left_release_cone_length_end,
            item.left_release_effect_peak,
            item.trail_shader_mode,
            item.trail_custom_material,
            item.playback,
            item.trail_start_frame,
            item.trail_duration,
            item.animation_speed,
            item.animation_speed_initialized,
            item.attack_event_frame,
            item.left_trail_enabled,
            item.source_kind,
            item.source_action,
            item.mirror_animation,
            item.reverse_animation,
            item.rotation_degrees,
            item.trail_emit_light,
            item.release_emit_light,
            item.left_release_emit_light,
            item.release_arc_thickness,
            item.left_release_arc_thickness,
        )

    return values


def initialize_animation_mappings(scene):
    if not scene:
        return

    previous = get_old_mapping_values(
        scene
    )

    scene.johan_animation_mappings.clear()

    for (
        action_name,
        display_name
    ) in GAME_ACTIONS:
        item = scene.johan_animation_mappings.add()

        item.action_name = action_name
        item.display_name = display_name

        old = previous.get(
            action_name
        )

        if old:
            item.enabled = old[0]
            item.source_path = old[1]
            item.trail_enabled = old[2]
            item.trail_color = old[3]
            item.trail_fade_length = old[4]
            item.trail_core_brightness = old[5]
            item.trail_edge_softness = old[6]
            item.trail_noise = old[7]
            item.release_effect_enabled = old[8]
            item.release_effect_shape = old[9]
            item.release_cone_reversed = old[10]
            item.release_effect_frame = old[11]
            item.release_effect_duration = old[12]
            item.release_effect_color = old[13]
            item.release_effect_brightness = old[14]
            item.release_effect_size = old[15]
            item.release_cone_length = old[16]
            item.release_cone_radius = old[17]
            item.release_cone_radius_2 = old[18]
            item.release_cone_curve = old[19]
            item.release_cone_base_roundness = old[20]
            item.release_shader_mode = old[21]
            item.release_custom_material = old[22]
            item.left_release_effect_enabled = old[23]
            item.left_release_effect_shape = old[24]
            item.left_release_cone_reversed = old[25]
            item.left_release_effect_frame = old[26]
            item.left_release_effect_duration = old[27]
            item.left_release_effect_color = old[28]
            item.left_release_effect_brightness = old[29]
            item.left_release_effect_size = old[30]
            item.left_release_cone_length = old[31]
            item.left_release_cone_radius = old[32]
            item.left_release_cone_radius_2 = old[33]
            item.left_release_cone_curve = old[34]
            item.left_release_cone_base_roundness = old[35]
            item.left_release_shader_mode = old[36]
            item.left_release_custom_material = old[37]
            item.release_energy_palette = old[38]
            item.left_release_energy_palette = old[39]
            item.release_effect_size_start = old[40]
            item.release_effect_size_end = old[41]
            item.release_cone_length_start = old[42]
            item.release_cone_length_end = old[43]
            item.release_effect_peak = old[44]
            item.left_release_effect_size_start = old[45]
            item.left_release_effect_size_end = old[46]
            item.left_release_cone_length_start = old[47]
            item.left_release_cone_length_end = old[48]
            item.left_release_effect_peak = old[49]
            item.trail_shader_mode = old[50]
            item.trail_custom_material = old[51]
            item.playback = old[52]
            item.trail_start_frame = old[53]
            item.trail_duration = old[54]
            item.attack_event_frame = old[57]
            item.left_trail_enabled = old[58]
            item.source_kind = old[59]
            item.source_action = old[60]
            item.mirror_animation = old[61]
            item.reverse_animation = old[62]
            item.rotation_degrees = old[63]
            item.trail_emit_light = old[64]
            item.release_emit_light = old[65]
            item.left_release_emit_light = old[66]
            item.release_arc_thickness = old[67]
            item.left_release_arc_thickness = old[68]
            if old[56]:
                item.animation_speed = old[55]
            else:
                item.animation_speed = get_default_animation_speed(action_name)
            item.animation_speed_initialized = True

        else:
            item.enabled = defaults.ANIMATION_RENDER_ENABLED
            item.source_path = defaults.ANIMATION_SOURCE_PATH
            item.trail_enabled = defaults.TRAIL_ENABLED
            item.left_trail_enabled = False
            item.trail_color = defaults.TRAIL_COLOR
            item.trail_fade_length = defaults.TRAIL_FADE_LENGTH
            item.trail_core_brightness = defaults.TRAIL_CORE_BRIGHTNESS
            item.trail_edge_softness = defaults.TRAIL_EDGE_SOFTNESS
            item.trail_noise = defaults.TRAIL_NOISE
            item.release_effect_enabled = defaults.RELEASE_EFFECT_ENABLED
            item.release_effect_shape = defaults.RELEASE_EFFECT_SHAPE
            item.release_cone_reversed = defaults.RELEASE_CONE_REVERSED
            item.release_effect_frame = defaults.RELEASE_EFFECT_FRAME
            item.release_effect_duration = defaults.RELEASE_EFFECT_DURATION
            item.release_effect_color = defaults.RELEASE_EFFECT_COLOR
            item.release_effect_brightness = defaults.RELEASE_EFFECT_BRIGHTNESS
            item.release_effect_size = defaults.RELEASE_EFFECT_SIZE
            item.release_cone_length = defaults.RELEASE_CONE_LENGTH
            item.release_cone_radius = defaults.RELEASE_CONE_RADIUS
            item.release_cone_radius_2 = defaults.RELEASE_CONE_RADIUS_2
            item.release_cone_curve = defaults.RELEASE_CONE_CURVE
            item.release_cone_base_roundness = defaults.RELEASE_CONE_SHOULDER_SMOOTHNESS
            item.release_shader_mode = defaults.RELEASE_SHADER_MODE
            item.release_custom_material = None
            item.left_release_effect_enabled = False
            item.left_release_effect_shape = defaults.RELEASE_EFFECT_SHAPE
            item.left_release_cone_reversed = defaults.RELEASE_CONE_REVERSED
            item.left_release_effect_frame = defaults.RELEASE_EFFECT_FRAME
            item.left_release_effect_duration = defaults.RELEASE_EFFECT_DURATION
            item.left_release_effect_color = defaults.RELEASE_EFFECT_COLOR
            item.left_release_effect_brightness = defaults.RELEASE_EFFECT_BRIGHTNESS
            item.left_release_effect_size = defaults.RELEASE_EFFECT_SIZE
            item.left_release_cone_length = defaults.RELEASE_CONE_LENGTH
            item.left_release_cone_radius = defaults.RELEASE_CONE_RADIUS
            item.left_release_cone_radius_2 = defaults.RELEASE_CONE_RADIUS_2
            item.left_release_cone_curve = defaults.RELEASE_CONE_CURVE
            item.left_release_cone_base_roundness = defaults.RELEASE_CONE_SHOULDER_SMOOTHNESS
            item.left_release_shader_mode = defaults.RELEASE_SHADER_MODE
            item.left_release_custom_material = None
            item.release_energy_palette = defaults.RELEASE_ENERGY_PALETTE
            item.left_release_energy_palette = defaults.RELEASE_ENERGY_PALETTE
            item.release_effect_size_start = defaults.RELEASE_EFFECT_SIZE_START
            item.release_effect_size_end = defaults.RELEASE_EFFECT_SIZE_END
            item.release_cone_length_start = defaults.RELEASE_CONE_LENGTH_START
            item.release_cone_length_end = defaults.RELEASE_CONE_LENGTH_END
            item.release_effect_peak = defaults.RELEASE_EFFECT_PEAK
            item.left_release_effect_size_start = defaults.RELEASE_EFFECT_SIZE_START
            item.left_release_effect_size_end = defaults.RELEASE_EFFECT_SIZE_END
            item.left_release_cone_length_start = defaults.RELEASE_CONE_LENGTH_START
            item.left_release_cone_length_end = defaults.RELEASE_CONE_LENGTH_END
            item.left_release_effect_peak = defaults.RELEASE_EFFECT_PEAK
            item.release_arc_thickness = defaults.RELEASE_ARC_THICKNESS
            item.left_release_arc_thickness = defaults.RELEASE_ARC_THICKNESS
            item.trail_shader_mode = defaults.TRAIL_SHADER_MODE
            item.trail_custom_material = None
            item.playback = defaults.ANIMATION_PLAYBACK
            item.trail_start_frame = defaults.TRAIL_START_FRAME
            item.trail_duration = defaults.TRAIL_DURATION
            item.animation_speed = get_default_animation_speed(action_name)
            item.animation_speed_initialized = True


def get_mapping(
    scene,
    action_name
):
    if not mappings_initialized(
        scene
    ):
        return None

    for item in scene.johan_animation_mappings:
        if item.action_name == action_name:
            return item

    return None


def mapping_has_source(mapping):
    if not mapping:
        return False

    if mapping.source_kind == 'ACTION':
        return mapping.source_action is not None

    return bool(mapping.source_path)


def get_source_filepath(
    scene,
    action_name
):
    mapping = get_mapping(
        scene,
        action_name
    )

    if not mapping:
        return None

    if mapping.source_kind != 'FILE':
        return None

    if not mapping.source_path:
        return None

    root = paths.get_animations_folder()

    if not root:
        return None

    filepath = os.path.join(
        root,
        mapping.source_path
    )

    if not os.path.isfile(
        filepath
    ):
        return None

    return filepath


def get_source_action(scene, action_name):
    mapping = get_mapping(scene, action_name)

    if not mapping or mapping.source_kind != 'ACTION':
        return None

    return mapping.source_action


def get_source_folder(
    scene,
    action_name
):
    mapping = get_mapping(
        scene,
        action_name
    )

    if (
        not mapping
        or mapping.source_kind != 'FILE'
        or not mapping.source_path
    ):
        return ""

    return os.path.dirname(
        mapping.source_path
    )


def find_best_match(
    action_name,
    candidates
):
    hints = AUTO_MAP_HINTS.get(
        action_name,
        ()
    )

    if not hints:
        return None

    best = None
    best_score = 0

    for candidate in candidates:
        filename = candidate[0]
        relative_path = candidate[1]

        candidate_text = normalize_match_name(
            os.path.splitext(
                relative_path
            )[0]
        )

        score = 0

        for (
            phrase,
            value
        ) in hints:
            normalized_phrase = (
                normalize_match_name(
                    phrase
                )
            )

            if normalized_phrase in candidate_text:
                score = max(
                    score,
                    value
                )

        if score <= 0:
            continue

        #
        # Slight preference for shorter / more exact filenames.
        #
        score -= min(
            len(candidate_text),
            100
        ) * 0.001

        if score > best_score:
            best_score = score
            best = candidate

    return best


def auto_map_empty_actions(scene):
    if not mappings_initialized(
        scene
    ):
        initialize_animation_mappings(
            scene
        )

    candidates = scan_animation_library()
    candidates.extend(
        (
            action.name,
            "ACTION::" + action.name,
            "This File",
        )
        for action in get_local_source_actions()
    )

    if not candidates:
        return 0

    mapped = 0

    for mapping in scene.johan_animation_mappings:
        if mapping_has_source(mapping):
            continue

        best = find_best_match(
            mapping.action_name,
            candidates
        )

        if not best:
            continue

        (
            filename,
            relative_path,
            folder
        ) = best

        if relative_path.startswith("ACTION::"):
            mapping.source_kind = 'ACTION'
            mapping.source_action = bpy.data.actions.get(
                relative_path[len("ACTION::"):]
            )
            mapping.source_action.use_fake_user = True
            mapping.source_path = ""
        else:
            mapping.source_path = relative_path
            mapping.source_kind = 'FILE'
            mapping.source_action = None

        mapping.enabled = True

        mapped += 1

        print(
            f"Auto-map: "
            f"{mapping.action_name} -> "
            f"{relative_path}"
        )

    return mapped


def refresh_animation_library(
    scene,
    auto_map=False
):
    if not scene:
        raise RuntimeError(
            "No active Blender scene."
        )

    old_mapping_values = get_old_mapping_values(
        scene
    )

    scene.johan_animation_items.clear()

    library_files = scan_animation_library()

    for (
        filename,
        relative_path,
        folder
    ) in library_files:
        item = scene.johan_animation_items.add()

        if filename.lower().endswith(".combo.json"):
            item.name = filename[:-len(".combo.json")]
        else:
            item.name = os.path.splitext(
                filename
            )[0]

        item.relative_path = relative_path
        item.folder = folder

    scene.johan_animation_mappings.clear()

    for (
        action_name,
        display_name
    ) in GAME_ACTIONS:
        item = scene.johan_animation_mappings.add()

        item.action_name = action_name
        item.display_name = display_name

        previous = old_mapping_values.get(
            action_name
        )

        if previous:
            item.enabled = previous[0]
            item.source_path = previous[1]
            item.trail_enabled = previous[2]
            item.trail_color = previous[3]
            item.trail_fade_length = previous[4]
            item.trail_core_brightness = previous[5]
            item.trail_edge_softness = previous[6]
            item.trail_noise = previous[7]
            item.release_effect_enabled = previous[8]
            item.release_effect_shape = previous[9]
            item.release_cone_reversed = previous[10]
            item.release_effect_frame = previous[11]
            item.release_effect_duration = previous[12]
            item.release_effect_color = previous[13]
            item.release_effect_brightness = previous[14]
            item.release_effect_size = previous[15]
            item.release_cone_length = previous[16]
            item.release_cone_radius = previous[17]
            item.release_cone_radius_2 = previous[18]
            item.release_cone_curve = previous[19]
            item.release_cone_base_roundness = previous[20]
            item.release_shader_mode = previous[21]
            item.release_custom_material = previous[22]
            item.left_release_effect_enabled = previous[23]
            item.left_release_effect_shape = previous[24]
            item.left_release_cone_reversed = previous[25]
            item.left_release_effect_frame = previous[26]
            item.left_release_effect_duration = previous[27]
            item.left_release_effect_color = previous[28]
            item.left_release_effect_brightness = previous[29]
            item.left_release_effect_size = previous[30]
            item.left_release_cone_length = previous[31]
            item.left_release_cone_radius = previous[32]
            item.left_release_cone_radius_2 = previous[33]
            item.left_release_cone_curve = previous[34]
            item.left_release_cone_base_roundness = previous[35]
            item.left_release_shader_mode = previous[36]
            item.left_release_custom_material = previous[37]
            item.release_energy_palette = previous[38]
            item.left_release_energy_palette = previous[39]
            item.release_effect_size_start = previous[40]
            item.release_effect_size_end = previous[41]
            item.release_cone_length_start = previous[42]
            item.release_cone_length_end = previous[43]
            item.release_effect_peak = previous[44]
            item.left_release_effect_size_start = previous[45]
            item.left_release_effect_size_end = previous[46]
            item.left_release_cone_length_start = previous[47]
            item.left_release_cone_length_end = previous[48]
            item.left_release_effect_peak = previous[49]
            item.trail_shader_mode = previous[50]
            item.trail_custom_material = previous[51]
            item.playback = previous[52]
            item.trail_start_frame = previous[53]
            item.trail_duration = previous[54]
            item.attack_event_frame = previous[57]
            item.left_trail_enabled = previous[58]
            item.source_kind = previous[59]
            item.source_action = previous[60]
            item.mirror_animation = previous[61]
            item.reverse_animation = previous[62]
            item.rotation_degrees = previous[63]
            item.trail_emit_light = previous[64]
            item.release_emit_light = previous[65]
            item.left_release_emit_light = previous[66]
            item.release_arc_thickness = previous[67]
            item.left_release_arc_thickness = previous[68]
            if previous[56]:
                item.animation_speed = previous[55]
            else:
                item.animation_speed = get_default_animation_speed(action_name)
            item.animation_speed_initialized = True

        else:
            item.enabled = defaults.ANIMATION_RENDER_ENABLED
            item.source_path = defaults.ANIMATION_SOURCE_PATH
            item.trail_enabled = defaults.TRAIL_ENABLED
            item.left_trail_enabled = False
            item.trail_color = defaults.TRAIL_COLOR
            item.trail_fade_length = defaults.TRAIL_FADE_LENGTH
            item.trail_core_brightness = defaults.TRAIL_CORE_BRIGHTNESS
            item.trail_edge_softness = defaults.TRAIL_EDGE_SOFTNESS
            item.trail_noise = defaults.TRAIL_NOISE
            item.release_effect_enabled = defaults.RELEASE_EFFECT_ENABLED
            item.release_effect_shape = defaults.RELEASE_EFFECT_SHAPE
            item.release_cone_reversed = defaults.RELEASE_CONE_REVERSED
            item.release_effect_frame = defaults.RELEASE_EFFECT_FRAME
            item.release_effect_duration = defaults.RELEASE_EFFECT_DURATION
            item.release_effect_color = defaults.RELEASE_EFFECT_COLOR
            item.release_effect_brightness = defaults.RELEASE_EFFECT_BRIGHTNESS
            item.release_effect_size = defaults.RELEASE_EFFECT_SIZE
            item.release_cone_length = defaults.RELEASE_CONE_LENGTH
            item.release_cone_radius = defaults.RELEASE_CONE_RADIUS
            item.release_cone_radius_2 = defaults.RELEASE_CONE_RADIUS_2
            item.release_cone_curve = defaults.RELEASE_CONE_CURVE
            item.release_cone_base_roundness = defaults.RELEASE_CONE_SHOULDER_SMOOTHNESS
            item.release_shader_mode = defaults.RELEASE_SHADER_MODE
            item.release_custom_material = None
            item.left_release_effect_enabled = False
            item.left_release_effect_shape = defaults.RELEASE_EFFECT_SHAPE
            item.left_release_cone_reversed = defaults.RELEASE_CONE_REVERSED
            item.left_release_effect_frame = defaults.RELEASE_EFFECT_FRAME
            item.left_release_effect_duration = defaults.RELEASE_EFFECT_DURATION
            item.left_release_effect_color = defaults.RELEASE_EFFECT_COLOR
            item.left_release_effect_brightness = defaults.RELEASE_EFFECT_BRIGHTNESS
            item.left_release_effect_size = defaults.RELEASE_EFFECT_SIZE
            item.left_release_cone_length = defaults.RELEASE_CONE_LENGTH
            item.left_release_cone_radius = defaults.RELEASE_CONE_RADIUS
            item.left_release_cone_radius_2 = defaults.RELEASE_CONE_RADIUS_2
            item.left_release_cone_curve = defaults.RELEASE_CONE_CURVE
            item.left_release_cone_base_roundness = defaults.RELEASE_CONE_SHOULDER_SMOOTHNESS
            item.left_release_shader_mode = defaults.RELEASE_SHADER_MODE
            item.left_release_custom_material = None
            item.release_energy_palette = defaults.RELEASE_ENERGY_PALETTE
            item.left_release_energy_palette = defaults.RELEASE_ENERGY_PALETTE
            item.release_effect_size_start = defaults.RELEASE_EFFECT_SIZE_START
            item.release_effect_size_end = defaults.RELEASE_EFFECT_SIZE_END
            item.release_cone_length_start = defaults.RELEASE_CONE_LENGTH_START
            item.release_cone_length_end = defaults.RELEASE_CONE_LENGTH_END
            item.release_effect_peak = defaults.RELEASE_EFFECT_PEAK
            item.left_release_effect_size_start = defaults.RELEASE_EFFECT_SIZE_START
            item.left_release_effect_size_end = defaults.RELEASE_EFFECT_SIZE_END
            item.left_release_cone_length_start = defaults.RELEASE_CONE_LENGTH_START
            item.left_release_cone_length_end = defaults.RELEASE_CONE_LENGTH_END
            item.left_release_effect_peak = defaults.RELEASE_EFFECT_PEAK
            item.release_arc_thickness = defaults.RELEASE_ARC_THICKNESS
            item.left_release_arc_thickness = defaults.RELEASE_ARC_THICKNESS
            item.trail_shader_mode = defaults.TRAIL_SHADER_MODE
            item.trail_custom_material = None
            item.playback = defaults.ANIMATION_PLAYBACK
            item.trail_start_frame = defaults.TRAIL_START_FRAME
            item.trail_duration = defaults.TRAIL_DURATION
            item.animation_speed = get_default_animation_speed(action_name)
            item.animation_speed_initialized = True

    mapped = 0

    if auto_map:
        mapped = auto_map_empty_actions(
            scene
        )

    return (
        len(library_files),
        mapped,
    )


def get_selected_animation_sources(scene):
    if not mappings_initialized(
        scene
    ):
        return []

    result = []

    for mapping in scene.johan_animation_mappings:
        if not mapping.enabled:
            continue

        if not mapping_has_source(mapping):
            continue

        if mapping.source_kind == 'ACTION':
            result.append((
                mapping.action_name,
                'ACTION',
                mapping.source_action,
                "This File",
            ))
            continue

        root = paths.get_animations_folder()

        if not root:
            continue

        filepath = os.path.join(
            root,
            mapping.source_path
        )

        if not os.path.isfile(
            filepath
        ):
            continue

        folder = os.path.dirname(
            mapping.source_path
        )

        result.append((
            mapping.action_name,
            'FILE',
            filepath,
            folder,
        ))

    return result


def get_selected_animation_files(scene):
    return get_selected_animation_sources(scene)


def get_selected_count(scene):
    if not mappings_initialized(
        scene
    ):
        return 0

    return sum(
        1
        for item in scene.johan_animation_mappings
        if (
            item.enabled
            and mapping_has_source(item)
        )
    )


def get_enabled_count(scene):
    if not mappings_initialized(
        scene
    ):
        return 0

    return sum(
        1
        for item in scene.johan_animation_mappings
        if item.enabled
    )


def get_enabled_unassigned(scene):
    if not mappings_initialized(
        scene
    ):
        return []

    return [
        item.action_name
        for item in scene.johan_animation_mappings
        if (
            item.enabled
            and not mapping_has_source(item)
        )
    ]


def get_missing_files(scene):
    if not mappings_initialized(
        scene
    ):
        return []

    root = paths.get_animations_folder()

    if not root:
        return []

    missing = []

    for mapping in scene.johan_animation_mappings:
        if not mapping.enabled:
            continue

        if mapping.source_kind != 'FILE':
            continue

        if not mapping.source_path:
            continue

        filepath = os.path.join(
            root,
            mapping.source_path
        )

        if not os.path.isfile(
            filepath
        ):
            missing.append(
                mapping.action_name
            )

    return missing


def validate_mappings(scene):
    if not mappings_initialized(
        scene
    ):
        raise RuntimeError(
            "Animation mappings are not initialized."
        )

    enabled = [
        item
        for item in scene.johan_animation_mappings
        if item.enabled
    ]

    if not enabled:
        raise RuntimeError(
            "No game actions are enabled."
        )

    file_enabled = any(
        item.source_kind == 'FILE' and item.source_path
        for item in enabled
    )

    if file_enabled:
        root = paths.get_animations_folder()

        if not root or not os.path.isdir(root):
            raise RuntimeError("Animations folder does not exist.")

    unassigned = get_enabled_unassigned(
        scene
    )

    if unassigned:
        raise RuntimeError(
            "Enabled game actions have no animation assigned:\n"
            + ", ".join(
                unassigned
            )
        )

    missing = get_missing_files(
        scene
    )

    if missing:
        raise RuntimeError(
            "Mapped animation files are missing:\n"
            + ", ".join(
                missing
            )
        )


def initialize_scene(scene):
    if not scene:
        return

    refresh_animation_library(
        scene,
        auto_map=False
    )


def deferred_initialize():
    scene = (
        bpy.context.scene
        if bpy.context
        else None
    )

    if not scene:
        return 0.25

    try:
        initialize_scene(
            scene
        )

    except Exception as e:
        print(
            "Johan animation library initialization failed:"
        )

        print(
            str(e)
        )

    return None


@persistent
def on_load_post(dummy):
    try:
        deferred_initialize()

    except Exception as e:
        print(
            "Johan animation library load initialization failed:"
        )

        print(
            str(e)
        )


def get_action_from_mapping(
    scene,
    action_name
):
    mapping = get_mapping(
        scene,
        action_name
    )

    if (
        not mapping
        or not mapping_has_source(mapping)
    ):
        return None

    return bpy.data.actions.get(
        action_name
    )


def clear_generated_action(
    action_name
):
    action = bpy.data.actions.get(
        action_name
    )

    if not action:
        return

    if not action.get(
        "johan_generated_animation",
        False
    ):
        return

    bpy.data.actions.remove(
        action
    )


def clear_all_generated_actions():
    generated = [
        action
        for action in bpy.data.actions
        if action.get(
            "johan_generated_animation",
            False
        )
    ]

    for action in generated:
        bpy.data.actions.remove(
            action
        )


def choose_mapping_source(
    scene,
    action_name,
    relative_path
):
    mapping = get_mapping(
        scene,
        action_name
    )

    if not mapping:
        raise RuntimeError(
            f"Could not find animation mapping '{action_name}'."
        )

    mapping.source_path = (
        relative_path
    )
    mapping.source_kind = 'FILE'
    mapping.source_action = None

    mapping.enabled = bool(
        relative_path
    )


def clear_mapping(
    scene,
    action_name
):
    mapping = get_mapping(
        scene,
        action_name
    )

    if not mapping:
        return

    mapping.source_path = ""
    mapping.source_action = None
    mapping.source_kind = 'FILE'
    mapping.enabled = False


def clear_all_mappings(scene):
    if not mappings_initialized(
        scene
    ):
        initialize_animation_mappings(
            scene
        )

    for mapping in scene.johan_animation_mappings:
        mapping.source_path = ""
        mapping.source_action = None
        mapping.source_kind = 'FILE'
        mapping.enabled = False


def get_mapped_action_names(scene):
    if not mappings_initialized(
        scene
    ):
        return []

    return [
        mapping.action_name
        for mapping in scene.johan_animation_mappings
        if mapping_has_source(mapping)
    ]


def get_enabled_action_names(scene):
    if not mappings_initialized(
        scene
    ):
        return []

    return [
        mapping.action_name
        for mapping in scene.johan_animation_mappings
        if mapping.enabled
    ]


def get_render_action_names(scene):
    if not mappings_initialized(
        scene
    ):
        return []

    return [
        mapping.action_name
        for mapping in scene.johan_animation_mappings
        if (
            mapping.enabled
            and mapping_has_source(mapping)
        )
    ]


def get_mapping_summary(scene):
    if not mappings_initialized(
        scene
    ):
        return []

    result = []

    for mapping in scene.johan_animation_mappings:
        result.append({
            "action_name": mapping.action_name,
            "display_name": mapping.display_name,
            "enabled": mapping.enabled,
            "source_path": mapping.source_path,
        })

    return result


def update_library_preserving_mappings(
    scene
):
    return refresh_animation_library(
        scene,
        auto_map=False
    )


def ensure_library_initialized(
    scene
):
    if mappings_initialized(
        scene
    ):
        return

    initialize_scene(
        scene
    )


class JOHAN_OT_refresh_animation_library(
    bpy.types.Operator
):
    bl_idname = (
        "johan.refresh_animation_library"
    )

    bl_label = (
        "Refresh Animation Library"
    )

    bl_description = (
        "Rescan the animation FBX library "
        "while preserving current game-action mappings"
    )

    def execute(
        self,
        context
    ):
        try:
            (
                count,
                mapped
            ) = refresh_animation_library(
                context.scene,
                auto_map=False
            )

        except Exception as e:
            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            f"Found {count} animation FBX files."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_auto_map_animations(
    bpy.types.Operator
):
    bl_idname = (
        "johan.auto_map_animations"
    )

    bl_label = (
        "Auto-Map Empty Animations"
    )

    bl_description = (
        "Automatically assign likely FBX animations "
        "to currently empty game actions"
    )

    def execute(
        self,
        context
    ):
        try:
            refresh_animation_library(
                context.scene,
                auto_map=False
            )

            mapped = (
                auto_map_empty_actions(
                    context.scene
                )
            )

        except Exception as e:
            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            f"Auto-mapped {mapped} action(s)."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_choose_animation(
    bpy.types.Operator
):
    bl_idname = (
        "johan.choose_animation"
    )

    bl_label = (
        "Choose Animation"
    )

    bl_description = (
        "Choose an FBX or combined-animation source for this game action"
    )

    bl_property = (
        "source_choice"
    )

    action_name: bpy.props.StringProperty()

    source_choice: bpy.props.EnumProperty(
        name="Animation",
        items=get_picker_items
    )

    def invoke(
        self,
        context,
        event
    ):
        mapping = get_mapping(
            context.scene,
            self.action_name
        )

        items = get_picker_items(
            self,
            context
        )

        valid_ids = {
            item[0]
            for item in items
        }

        if (
            mapping
            and mapping_has_source(mapping)
        ):
            selected_id = (
                "ACTION::" + mapping.source_action.name
                if mapping.source_kind == 'ACTION' and mapping.source_action
                else "FILE::" + mapping.source_path
            )
            self.source_choice = selected_id if selected_id in valid_ids else "__NONE__"

        else:
            self.source_choice = (
                "__NONE__"
            )

        context.window_manager.invoke_search_popup(
            self
        )

        return {
            'RUNNING_MODAL'
        }

    def execute(
        self,
        context
    ):
        mapping = get_mapping(
            context.scene,
            self.action_name
        )

        if not mapping:
            self.report(
                {'ERROR'},
                f"Could not find mapping "
                f"'{self.action_name}'."
            )

            return {
                'CANCELLED'
            }

        if self.source_choice == "__NONE__":
            mapping.source_path = ""
            mapping.source_action = None
            mapping.source_kind = 'FILE'
            mapping.enabled = False

            self.report(
                {'INFO'},
                f"Cleared {self.action_name}."
            )

            return {
                'FINISHED'
            }

        if self.source_choice.startswith("ACTION::"):
            action_name = self.source_choice[len("ACTION::"):]
            source_action = bpy.data.actions.get(action_name)

            if not source_action:
                self.report({'ERROR'}, f"Action '{action_name}' no longer exists.")
                return {'CANCELLED'}

            mapping.source_kind = 'ACTION'
            source_action.use_fake_user = True
            mapping.source_action = source_action
            mapping.source_path = ""
        elif self.source_choice.startswith("FILE::"):
            mapping.source_kind = 'FILE'
            mapping.source_action = None
            mapping.source_path = self.source_choice[len("FILE::"):]
        else:
            self.report({'ERROR'}, "Unknown animation source selection.")
            return {'CANCELLED'}

        mapping.enabled = (
            True
        )

        #
        # Build immediately after choosing.
        #
        # Do this from the explicit operator rather than an RNA update
        # callback. Heavy FBX import/baking from property callbacks is
        # fragile and can fire during file load or UI updates.
        #
        try:
            from . import animations

            action, rebuilt = animations.build_single_mapped_animation(
                context.scene,
                self.action_name,
                force=False
            )

        except Exception as e:
            self.report(
                {'ERROR'},
                f"Mapped {self.action_name}, "
                f"but build failed: {e}"
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            f"{self.action_name} -> "
            f"{mapping.source_action.name if mapping.source_kind == 'ACTION' else mapping.source_path}"
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_rebuild_animation(
    bpy.types.Operator
):
    bl_idname = (
        "johan.rebuild_animation"
    )

    bl_label = (
        "Rebuild Animation"
    )

    bl_description = (
        "Rebuild this mapped game animation "
        "from its source FBX"
    )

    action_name: bpy.props.StringProperty()

    def execute(
        self,
        context
    ):
        try:
            from . import animations

            action, rebuilt = animations.build_single_mapped_animation(
                context.scene,
                self.action_name,
                force=True
            )

        except Exception as e:
            self.report(
                {'ERROR'},
                str(e)
            )

            return {
                'CANCELLED'
            }

        self.report(
            {'INFO'},
            f"Rebuilt {self.action_name}."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_clear_animation_mapping(
    bpy.types.Operator
):
    bl_idname = (
        "johan.clear_animation_mapping"
    )

    bl_label = (
        "Clear Animation Mapping"
    )

    bl_description = (
        "Clear this game action's source animation"
    )

    action_name: bpy.props.StringProperty()

    def execute(
        self,
        context
    ):
        mapping = get_mapping(
            context.scene,
            self.action_name
        )

        if not mapping:
            return {
                'CANCELLED'
            }

        mapping.source_path = ""
        mapping.source_action = None
        mapping.source_kind = 'FILE'
        mapping.enabled = False

        self.report(
            {'INFO'},
            f"Cleared {self.action_name}."
        )

        return {
            'FINISHED'
        }


class JOHAN_OT_set_active_animation(bpy.types.Operator):
    bl_idname = "johan.set_active_animation"
    bl_label = "Set Animation Active"
    bl_description = "Select the already-built Action for animation preview"

    action_name: bpy.props.StringProperty()

    def execute(self, context):
        from . import animations
        from . import rig

        action = bpy.data.actions.get(self.action_name)
        if not action:
            self.report(
                {'ERROR'},
                f"Action '{self.action_name}' has not been built yet."
            )
            return {'CANCELLED'}

        try:
            target = rig.get_target()
            animations.set_action_for_preview(target, context.scene, action)
        except Exception as error:
            self.report({'ERROR'}, str(error))
            return {'CANCELLED'}

        self.report({'INFO'}, f"Active animation: {self.action_name}")
        return {'FINISHED'}


classes = (
    JOHAN_PG_animation_item,
    JOHAN_PG_animation_mapping,
    JOHAN_OT_refresh_animation_library,
    JOHAN_OT_auto_map_animations,
    JOHAN_OT_choose_animation,
    JOHAN_OT_rebuild_animation,
    JOHAN_OT_clear_animation_mapping,
    JOHAN_OT_set_active_animation,
)


def register():
    for cls in classes:
        bpy.utils.register_class(
            cls
        )

    bpy.types.Scene.johan_animation_items = (
        bpy.props.CollectionProperty(
            type=JOHAN_PG_animation_item
        )
    )

    bpy.types.Scene.johan_animation_mappings = (
        bpy.props.CollectionProperty(
            type=JOHAN_PG_animation_mapping
        )
    )

    if (
        on_load_post
        not in bpy.app.handlers.load_post
    ):
        bpy.app.handlers.load_post.append(
            on_load_post
        )

    try:
        bpy.app.timers.register(
            deferred_initialize,
            first_interval=0.1
        )

    except Exception:
        pass


def unregister():
    if (
        on_load_post
        in bpy.app.handlers.load_post
    ):
        bpy.app.handlers.load_post.remove(
            on_load_post
        )

    if hasattr(
        bpy.types.Scene,
        "johan_animation_mappings"
    ):
        del bpy.types.Scene.johan_animation_mappings

    if hasattr(
        bpy.types.Scene,
        "johan_animation_items"
    ):
        del bpy.types.Scene.johan_animation_items

    for cls in reversed(
        classes
    ):
        bpy.utils.unregister_class(
            cls
        )
