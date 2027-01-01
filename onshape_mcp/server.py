"""Main MCP server for Onshape integration."""

import os
import sys
import asyncio
import base64
import json
import re
from collections import Counter
from typing import Any, Dict, Optional
import httpx
from dotenv import load_dotenv
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent, ImageContent
from loguru import logger

# Load environment variables from .env file before local imports read them.
# Look for .env in the package directory (where this server.py lives).
_package_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
load_dotenv(os.path.join(_package_dir, ".env"))

from .api.client import API_OFF, OnshapeClient, OnshapeCredentials, api_budget, api_enabled
from .api.partstudio import PartStudioManager
from .api.variables import VariableManager
from .api.variable_test import test_variable as _test_variable
from .api.cots import find_cots as _find_cots
from .api.part_properties import set_part_colors as _set_part_colors, set_part_properties as _set_part_properties
from .api.documents import DocumentManager, parse_document_url
from .builders.sketch import SketchBuilder, SketchPlane
from .builders.plate import expand_plate
from .builders.plate_layout import generate_plate, plate_steps
from .builders.layout import COLORS as LAYOUT_KINDS, generate_layout
from .builders.set_layout import generate_set
from .builders.chassis_layout import generate_chassis_plate
from .builders.components import BUILT_IN
from .builders.part_lighten import build_part_lighten
from .builders.relief_layout import generate_relief
from .builders.transmission import plan_transmission
from .builders.belts import generate_belts
from .builders.tube_layout import generate_tube
from .builders.tube import expand_tube
from .builders.tube_converter import build_tube_converter
from .api.assemble import TYPES as _JOINTS, assemble, plan_mechanism
from .api.assembly_batch import add_instances as _add_instances
from .api.delivery_check import check_part_studio as _check_part_studio
from .api.plate_read import changed_holes, read_plate, remember_holes
from .api.library import find_library_parts as _find_library_parts, read_component as _read_component
from .api.mechanism import (
    MateDriver, assembly_report, create_relation, run_positions, values_for_reading,
)
from .api.memory import NotRemembered, memory_note, remembering
from .api.templates import plan_template, register as _register_template, templates, use as _use_template
from .api.usage import balance, current_tool, set_balance, usage_summary
from .builders.mirror import build_mirror
from .api.sketch_inspect import (
    find_sketch as _find_sketch,
    inspect_sketch as _inspect_sketch_feature,
    list_sketches as _list_sketches,
    solved_geometry_script as _solved_geometry_script,
)
from .api.sketch_render import render_sketch_png as _render_sketch_png
from .builders.extrude import ExtrudeBuilder, ExtrudeEndType, ExtrudeType
from .builders.thicken import ThickenBuilder, ThickenType
from .api.assemblies import AssemblyManager
from .api.featurescript import FeatureScriptManager
from .api.export import ExportManager
from .api.feature_apply import (
    apply_feature_and_check,
    apply_assembly_feature_and_check,
    update_feature_params_and_check,
    update_features_and_check,
    FeatureApplyResult,
    _unwrap_fsvalue,
)
from .api.entities import EntityManager
from .api.describe import DescribeManager
from .api.measurements import MeasurementManager
from .api.custom_features import CustomFeatureManager
from .api.drawing_ocr import callouts_to_dict, extract_callouts
from .api.rendering import (
    ShadedViewManager,
    compose_reference_comparison,
    crop_cached_image,
    get_image,
    list_cached_image_ids,
    load_local_image,
    _put_image,
)
from .builders.mate import (
    MateBuilder, MateConnectorBuilder, MateType, build_mate_group, build_transform_matrix,
)
from .builders.fillet import FilletBuilder
from .builders.chamfer import ChamferBuilder, ChamferType
from .builders.shell import ShellBuilder
from .builders.offset_plane import OffsetPlaneBuilder
from .builders.revolve import RevolveBuilder, RevolveType
from .builders.pattern import LinearPatternBuilder, CircularPatternBuilder
from .builders.boolean import BooleanBuilder, BooleanType
from .analysis.collision import MeshStore, check_collisions
from .analysis.hardware import plan_hardware
from .analysis.plan_check import PLANES, SCREWS, check_plan
from .analysis.positioning import get_assembly_positions, set_absolute_position, align_to_face

# Configure loguru to output to stderr
logger.remove()  # Remove default handler
logger.add(
    sys.stderr,
    level="DEBUG",
    format="<green>{time:HH:mm:ss}</green> | <level>{level: <8}</level> | <cyan>{name}</cyan>:<cyan>{function}</cyan> - <level>{message}</level>",
)


# Initialize server. The `instructions` block loads into every client
# session (alongside SKILL.md if the user also wires that in), giving
# Claude a categorized tool index + gotchas up front so the first 10
# turns aren't spent guessing tool names.
_INSTRUCTIONS = """\
Jarvis Onshape MCP — drive real CAD. Tools are lazy-loaded (fetch schemas via
ToolSearch before calling). Use `describe_part_studio` as your verification
loop after every mutation — it returns topology + multi-view renders in one
call.

FRC robot work: load the skill `contexto-equipe` first. It has what the team decided
and what was learned about Onshape.

## Tool index

### Documents
- create_document — new doc. Returns (document_id, workspace_id, part_studio_id) in ONE call.
- get_document_summary / get_document — structure and metadata
- list_documents / search_documents — find existing
- get_elements / find_part_studios / get_parts — enumerate within a workspace
- create_part_studio / create_assembly — new elements inside a doc
- delete_document / delete_feature / delete_feature_by_name — cleanup

### Sketching
- generate_plate — plate with lightening pockets from holes and ribs. Plan and drawing cost no calls; creates native sketches in 6.
- generate_belts — belts and chains as smooth loops, from the centers and teeth. The plan is free, 2 calls for each height.
- generate_tube — drilled rectangular tube, or spacers, same way: the plan is free, native sketches in 4 to 8 calls.
- generate_layout — layout (master sketch) of the robot or mechanism, one small sketch for each subject. The plan is free, 1 call for each sketch. Before generate_set.
- generate_set — plates, tubes and spacers that fit together, from one master sketch, with the assembly. The plan is free.
- generate_chassis_plate — bottom plate of a square MK4i swerve chassis. The plan is free, native features in 10 to 16 calls.
- lighten_plate — triangular pockets in a plate as it is now, with the holes the team added. Run it again after a change.
- create_sketch — multi-primitive sketch. Two modes:
  * coordinate-first (no `id` on entities) — hand-compute positions, fast for 1-3 obvious primitives
  * constraint-first (each entity has an `id`, plus top-level `constraints[]`) — solver-driven, for drawings with tangencies / dimensions / concentricities. 14 constraint types supported.
- edit_sketch — iterate on an existing sketch. addEntities/addConstraints/removeIds; cascade-removes constraints that reference a removed entity, reports cascaded_removals structurally.
- create_sketch_rectangle / _rounded_rectangle_sketch — single rect fast path
- create_sketch_circle / _line / _arc — single primitives

All sketches accept either `plane` (Front/Top/Right) OR `faceId` (from
list_entities, or from create_offset_plane).

### Features (Part Studio)
- create_extrude — BLIND or SYMMETRIC; NEW / ADD / REMOVE / INTERSECT
- create_revolve / create_thicken
- create_fillet / create_chamfer
- create_shell — hollow a body; pass faceIds to remove; inward by default (bbox preserved)
- create_offset_plane — signed offset from a datum (Front/Top/Right) or a face; pass feature_id as faceId into any sketch primitive
- create_boolean — union / subtract / intersect existing bodies
- create_linear_pattern / create_circular_pattern
- write_featurescript_feature — escape hatch: threads, helices, sweeps, lofts, anything not primitive. Takes a complete FS source file.
- update_feature — patch params on an existing feature (iteration)

### Introspection (USE OFTEN)
- describe_part_studio — topology + multi-view renders in one call. First stop after every mutation.
- list_entities — faces/edges/vertices with filters: outward_axis, at_z_mm, geometryType, radius_range_mm, length_range_mm
- get_features / get_body_details — feature tree with statuses, per-part face/edge IDs
- get_mass_properties / get_bounding_box / measure
- get_face_coordinate_system — outward-facing coord frame for a face

### Rendering
- render_part_studio_views / render_assembly_views — named views (iso/top/front/right/left/back/bottom)
- crop_image — zoom into a rendered image_id for detail
- list_cached_images — audit cached renders

### Variables (parametric driving)
- create_variable_studio — variables live in their OWN element, separate from Part Studios
- set_variable — upsert-by-name; string value like "25 mm" or "0.5 in"
- get_variables
- test_variable — try values, compare the solids with the current state, restore. Run it on every parametric part before calling it done.

### Assembly
- create_assembly / add_assembly_instance
- create_fastened_mate / _revolute_mate / _cylindrical_mate / _slider_mate / _mate_connector
- transform_instance / set_instance_position / align_instance_to_face
- add_assembly_instances — insert and place several parts in one call, also from a library
- plan_transmission — center distances of gears, belts and chains, no calls; read_component — measure a library part once, for generate_set
- find_cots — the FRCDesign.org parts library; find_library_parts — options of one part, or another document
- create_mate_group / create_mate_relation — rigid sets; coupled motion (cascade, gear, rack)
- get_mate_values / move_mates / check_motion — move a mechanism and check it along its travel
- get_assembly_report — mass, center of mass, part list
- assemble_mechanism — parts, groups, mates with limits and motion in one command. The plan is free.
- use_template — copy a ready part of the team with other measures: free list and plan, then 1 to 4 calls. Look here first.
- plan_hardware — screws and nuts for the holes in line, with room checked, ready to insert. Free.
- check_plan — overlaps, screws and heads of a plan against the remembered assembly, before creating. Free.
- set_api_balance — the real numbers of the year, and the ceiling of the approved plan. Free.
- Reading tools reuse earlier answers, with their date; `fresh: true` reads Onshape again after an edit by hand.
- set_variable / update_feature — take a list: many changes for the price of one.
- get_api_usage — calls spent. Onshape caps them per YEAR (2,500 on Free and EDU): prefer one batch call
- check_part_studio — delivery check: names, materials, statuses, hole sizes
- delete_instance — remove an instance; set_part_properties — name a part, copy a material from another part; set_part_colors — paint parts
- get_assembly / get_assembly_features / get_assembly_positions
- check_assembly_interference
- export_assembly / export_part_studio (STL / STEP / GLTF / …)

### FeatureScript
- eval_featurescript — read-only expression evaluation (for querying geometry)
- write_featurescript_feature — custom feature authoring; supports `quantity`, `string`, `boolean`, `real` parameter types

## Units and frames
- Bare numbers in lengths/offsets are MILLIMETERS. Strings like "0.5 in", "15 mm", "0.03 m" are explicit.
- `Front` is XZ (Y is the normal with sign flip); `Top` is XY; `Right` is YZ. `list_entities` reports outward_axis in world frame.

## Gotchas (read these before your first build)
- `create_extrude` with `operationType=REMOVE` on a picked face: the auto-flip heuristic keys off the geometric `normal`, not `outward_normal`. On shelled / hollowed faces they disagree — if a REMOVE returns 0 volume, re-sketch on a standard datum with explicit `depth` instead of a face sketch.
- Onshape has no section-view REST endpoint — only the UI's Shift+X makes them. Use `render_part_studio_views` with multiple named views instead.
- `write_featurescript_feature` with `opExtrude(operationType: ADD)` does NOT union with existing bodies — you need `opBoolean(UNION)` in the FS. The native `create_extrude` tool DOES union correctly (it goes through the public feature API, not the op-level FS layer).
- `create_shell` thickness is a positive length; direction is governed by `outward` (default false = inward). No sign gotcha here; the `opShell` sign-flip gotcha only applies when you write FS yourself.
- Variable Studios are separate elements — `create_variable_studio` first, then `set_variable` / `get_variables` target that element, NOT the Part Studio elementId.
- Deterministic face/edge IDs are stable across feature edits, but NEW features may remap them — always re-run `list_entities` or `describe_part_studio` after a mutation before referencing picked geometry.
- First mutating call on a Part Studio typically auto-creates a sketch on a datum; chain a sketch BEFORE attempting a feature that references geometry.
- Constraint-first `create_sketch`: `HORIZONTAL`/`VERTICAL` work on LINE entities only (on a point, use `DISTANCE(direction=VERTICAL, value="0 mm")` to pin to the horizontal axis). There is NO magic `origin` keyword — add a `{type:"point", id:"origin", at:[0,0]}` entity if you need a sketch-local anchor for parametric resize. Circles/arcs need center+radius SEEDS even when a constraint will drive final values. `POINT_ON` is not a separate type — use `COINCIDENT` with a point sub-ref.
"""

app = Server("onshape-mcp", instructions=_INSTRUCTIONS)

# Initialize Onshape client. Accept both naming conventions: upstream uses
# ONSHAPE_ACCESS_KEY/SECRET_KEY, Onshape's developer portal examples use
# ONSHAPE_API_KEY/SECRET. Fall back from the former to the latter.
_ak = os.getenv("ONSHAPE_ACCESS_KEY") or os.getenv("ONSHAPE_API_KEY", "")
_sk = os.getenv("ONSHAPE_SECRET_KEY") or os.getenv("ONSHAPE_API_SECRET", "")
credentials = OnshapeCredentials(access_key=_ak, secret_key=_sk)
client = OnshapeClient(credentials)
partstudio_manager = PartStudioManager(client)
variable_manager = VariableManager(client)
document_manager = DocumentManager(client)
assembly_manager = AssemblyManager(client)
featurescript_manager = FeatureScriptManager(client)
export_manager = ExportManager(client)
shaded_view_manager = ShadedViewManager(client)
entity_manager = EntityManager(client)
measurement_manager = MeasurementManager(client)
describe_manager = DescribeManager(client)
custom_feature_manager = CustomFeatureManager(client)



_ANCHOR = {
    "type": "string",
    "enum": ["CENTROID", "MID_AXIS_POINT", "TOP_AXIS_POINT", "BOTTOM_AXIS_POINT", "CENTER", "MID_POINT"],
    "description": "Point of the entity that holds the connector. Default: CENTROID for a flat "
                   "face, MID_AXIS_POINT for a hole or shaft. CENTER and MID_POINT are for edges.",
}
_MATE_OPTIONS = {
    "firstAnchor": _ANCHOR,
    "secondAnchor": _ANCHOR,
    "rotation": {"type": "number", "description": "Turns the first connector about its Z axis, in degrees. Use it when the part comes out rotated."},
    "flip": {"type": "boolean", "description": "Inverts the Z axis of the first connector. Use it when the part comes out upside down."},
}
_LENGTH = {"type": ["number", "string"]}
_GENERATORS = {"generate_plate": generate_plate, "generate_tube": generate_tube, "generate_set": generate_set, "generate_layout": generate_layout,
               "generate_chassis_plate": generate_chassis_plate, "generate_belts": generate_belts}
_SHOWN_TEMPLATES: set[str] = set()  # the same for use_template
_SHOWN_MECHANISMS: set[str] = set()  # inputs of assemble_mechanism whose plan was shown in this run
_READ_PLATES: dict[tuple, tuple[str, dict]] = {}  # Part Studio -> input and plate of the last lighten_plate plan
_GROUPS = {"type": "array", "items": {"type": "string"}, "description": "Ids of the groups of holes it has"}
_HEIGHTS = {"type": ["number", "string", "array"], "description": "Height of its bottom. A list makes one copy at each. Default 0"}
_MATERIAL = {"type": "string", "enum": ["6061", "7075", "policarbonato"], "description": "For the weight only. Default 6061"}


_SWERVE = {"type": ["object", "boolean"], "required": ["frame"], "description": "Required to check or place parts. Robot with SDS MK4i: refuses or reports what enters the swing of a wheel or a module. "
           "Needs the real position: robot center on the origin. false only if the robot has no swerve, or the parts are not in their place yet: "
           "then run check_plan with the real position before creating",
           "properties": {"frame": {"type": ["number", "string"], "description": "Outside of the square frame, such as 27 in"},
                          "ground": {"type": ["number", "string"], "description": "Height of the floor in the model. Default 0"}}}
_PLACE = {
    **{f"translate{a}": {"type": ["number", "string"]} for a in "XYZ"},
    **{f"rotate{a}": {"type": "number"} for a in "XYZ"},
    "rotateAbout": {"type": "array", "items": {"type": ["number", "string"]}, "minItems": 3, "maxItems": 3},
}
_INSTANCE = {
    "partStudioElementId": {"type": "string"},
    "partId": {"type": "string", "description": "Leave out for a Part Studio with one part, such as a library part whose id changes with the configuration"},
    "isAssembly": {"type": "boolean", "description": "partStudioElementId is an assembly"},
    "documentId": {"type": "string", "description": "Only for another document"},
    "versionId": {"type": "string", "description": "Required with documentId"},
    "configuration": {"type": "string", "description": "id=value;id=value"},
    "fixed": {"type": "boolean", "description": "Ground it. Fix one part of the assembly. Onshape ignores it for an assembly inserted in another"},
    **_PLACE,
}
_CONTOUR = {
    "outline": {"type": "array", "items": {"type": "array"}, "description": "Corners [x, y]"},
    "rect": {"type": "array", "minItems": 4, "maxItems": 4, "description": "[x0, y0, x1, y1]"},
    "at": {"type": "array", "description": "Center of `diameter`"},
    "diameter": {"type": ["number", "string"]},
}
_IDS = {"type": "array", "items": {"type": "string"}}


def _element_schema(element: str, properties: dict, required: list[str]) -> dict:
    return {
        "type": "object",
        "properties": {
            "documentId": {"type": "string", "description": "Document ID"},
            "workspaceId": {"type": "string", "description": "Workspace ID"},
            "elementId": {"type": "string", "description": f"{element} element ID"},
            **properties,
        },
        "required": ["documentId", "workspaceId", "elementId", *required],
    }


# Tools that only look. A tool that reads to change something always asks Onshape.
_REMEMBERING_TOOLS = frozenset({
    "get_assembly", "get_assembly_features", "get_assembly_positions", "get_assembly_report", "get_mate_values",
    "check_assembly_interference", "render_assembly_views", "render_part_studio_views", "render_sketch", "inspect_sketch",
    "list_sketches", "get_parts", "get_features", "get_elements", "get_document_summary", "get_body_details", "get_mass_properties",
    "get_bounding_box", "get_variables", "get_face_coordinate_system", "describe_part_studio", "check_part_studio", "list_entities",
    "measure", "eval_featurescript", "find_library_parts", "read_component",
})
_FRESH = {"type": "boolean", "description": "Read Onshape again instead of the memory of the plugin. Use it when somebody changed "
          "the CAD by hand. Default false"}


@app.list_tools()
async def advertised_tools() -> list[Tool]:
    """The tools, with the options that every reading tool has."""
    tools = await list_tools()
    for tool in tools:
        if tool.name in _REMEMBERING_TOOLS:
            tool.inputSchema["properties"]["fresh"] = _FRESH
    return tools


async def list_tools() -> list[Tool]:
    """List available MCP tools."""
    return [
        Tool(
            name="create_sketch_rectangle",
            description=(
                "Create a rectangular sketch in a Part Studio. "
                "Sketch location: pass either `plane` (standard datum: Front/Top/Right) "
                "or `faceId` (deterministic ID of a face from `list_entities`). "
                "Pass `faceId` to sketch on an existing part face; if both are given, "
                "`faceId` wins and a warning is returned."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Sketch name", "default": "Sketch"},
                    "plane": {
                        "type": "string",
                        "enum": ["Front", "Top", "Right"],
                        "description": "Standard datum plane. Defaults to Front if neither plane nor faceId is given.",
                    },
                    "faceId": {
                        "type": "string",
                        "description": "Deterministic ID of an existing face to sketch on (get from `list_entities`). Mutually exclusive with `plane`; wins if both given.",
                    },
                    "corner1": {
                        "type": "array",
                        "items": {"type": ["number", "string"]},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "First corner [x, y]. Bare numbers are mm; use strings like \"10 mm\" or \"0.5 in\" for explicit units.",
                    },
                    "corner2": {
                        "type": "array",
                        "items": {"type": ["number", "string"]},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "Opposite corner [x, y]. Same convention as corner1.",
                    },
                    "variableWidth": {
                        "type": "string",
                        "description": "Optional variable name for width",
                    },
                    "variableHeight": {
                        "type": "string",
                        "description": "Optional variable name for height",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "corner1", "corner2"],
            },
        ),
        Tool(
            name="create_rounded_rectangle_sketch",
            description=(
                "Create a rounded rectangle sketch (4 lines + 4 tangent corner "
                "arcs) in ONE feature. Use instead of hand-rolling 4 lines + 4 "
                "arcs with the per-primitive tools -- fewer turns and no "
                "radians/degrees mistakes. Sketch location: pass either "
                "`plane` (Front/Top/Right) or `faceId` (from `list_entities`). "
                "`faceId` wins when both are given. `cornerRadius` must be > 0 "
                "and no more than half the short side of the bounding rect "
                "(otherwise there'd be no straight segments left)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Sketch name", "default": "Sketch"},
                    "plane": {
                        "type": "string",
                        "enum": ["Front", "Top", "Right"],
                        "description": "Standard datum plane. Defaults to Front if neither plane nor faceId is given.",
                    },
                    "faceId": {
                        "type": "string",
                        "description": "Deterministic ID of an existing face (from `list_entities`). Mutually exclusive with `plane`; wins if both given.",
                    },
                    "corner1": {
                        "type": "array",
                        "items": {"type": ["number", "string"]},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "First corner of the bounding rect [x, y]. Bare numbers are mm; use \"10 mm\" / \"0.5 in\" for explicit units.",
                    },
                    "corner2": {
                        "type": "array",
                        "items": {"type": ["number", "string"]},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "Opposite corner of the bounding rect [x, y]. Same convention as corner1.",
                    },
                    "cornerRadius": {
                        "type": ["number", "string"],
                        "description": "Fillet radius at each corner. Bare numbers are mm; use explicit units for in/cm/m.",
                    },
                },
                "required": [
                    "documentId", "workspaceId", "elementId",
                    "corner1", "corner2", "cornerRadius",
                ],
            },
        ),
        Tool(
            name="create_extrude",
            description=(
                "Extrude a sketch, or only some of its regions. One master sketch can feed many "
                "parts and heights: pick the contour with `regionPoints` and the height with "
                "`startOffset`, instead of a new plane and a new sketch. Costs 1 call."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Extrude name", "default": "Extrude"},
                    "sketchFeatureId": {"type": "string", "description": "ID of sketch to extrude"},
                    "depth": {
                        "type": ["number", "string"],
                        "description": "Extrude depth. Bare numbers are mm (CAD default); use \"15 mm\", \"0.5 in\", \"0.03 m\" etc. for explicit units, or an expression such as \"#length-#pitch*2\".",
                    },
                    "variableDepth": {
                        "type": "string",
                        "description": "Optional variable name for depth",
                    },
                    "operationType": {
                        "type": "string",
                        "enum": ["NEW", "ADD", "REMOVE", "INTERSECT"],
                        "description": "Extrude operation type",
                        "default": "NEW",
                    },
                    "oppositeDirection": {
                        "type": "boolean",
                        "description": (
                            "If true, extrude in the direction OPPOSITE the sketch normal. "
                            "For REMOVE on a sketched picked face this tool auto-flips to "
                            "true regardless of what you pass — because the default "
                            "(sketch-normal direction) cuts AWAY from the material and "
                            "silently removes nothing (Onshape returns featureStatus=INFO). "
                            "Use `forceOppositeDirection: false` to override the auto-flip "
                            "if you actually need the non-default direction (rare)."
                        ),
                    },
                    "forceOppositeDirection": {
                        "type": "boolean",
                        "description": (
                            "Escape hatch that disables the REMOVE+faceId auto-flip. "
                            "Pass true/false to bypass the heuristic entirely. Only use "
                            "this for the unusual case of deliberately cutting away from "
                            "the picked face (e.g. through from underneath). Leaving this "
                            "absent is correct 99% of the time."
                        ),
                    },
                    "endType": {
                        "type": "string",
                        "enum": ["BLIND", "SYMMETRIC", "THROUGH_ALL"],
                        "description": (
                            "End condition. BLIND: extrude one direction, `depth` is the "
                            "length. SYMMETRIC: extrude both sides of the sketch plane, "
                            "`depth` is the TOTAL length (depth/2 each side). Use SYMMETRIC "
                            "to avoid building two mirrored BLIND extrudes for features that "
                            "should straddle their sketch plane. THROUGH_ALL: both sides without end, "
                            "for cuts; `depth` is not used. It cuts every body in the way: with more "
                            "than one part, pass targetFeatureIds."
                        ),
                        "default": "BLIND",
                    },
                    "startOffset": {
                        "type": ["number", "string"],
                        "description": "Distance from the sketch plane to where the extrude starts. Replaces an offset plane. Measured along the sketch normal, even with oppositeDirection; negative goes the other way. Same units as depth.",
                    },
                    "regionPoints": {
                        "type": "array",
                        "items": {"type": "array", "items": {"type": "number"}, "minItems": 3, "maxItems": 3},
                        "description": "World points [x, y, z] in mm, on the sketch plane, one inside each region to extrude. Sketch (u, v) is [u, v, 0] on Top, [u, 0, v] on Front, [0, u, v] on Right. Lines that cross split a region: give a point for each piece. Default: all regions.",
                    },
                    "targetFeatureIds": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "For ADD, REMOVE and INTERSECT: touch only the bodies made by these features. Default: every body.",
                    },
                    "trackChanges": {
                        "type": "boolean",
                        "description": "Also return volume and faces that moved. 2 to 4 calls more. Default false: check once at the end with check_part_studio.",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "sketchFeatureId"],
            },
        ),
        Tool(
            name="create_thicken",
            description="Create a thicken feature from a sketch",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Thicken name", "default": "Thicken"},
                    "sketchFeatureId": {"type": "string", "description": "ID of sketch to thicken"},
                    "thickness": {
                        "type": ["number", "string"],
                        "description": "Thickness. Bare numbers are mm; use \"0.25 in\" / \"6 mm\" for explicit units.",
                    },
                    "variableThickness": {
                        "type": "string",
                        "description": "Optional variable name for thickness",
                    },
                    "operationType": {
                        "type": "string",
                        "enum": ["NEW", "ADD", "REMOVE", "INTERSECT"],
                        "description": "Thicken operation type",
                        "default": "NEW",
                    },
                    "midplane": {
                        "type": "boolean",
                        "description": "Thicken symmetrically from sketch plane",
                        "default": False,
                    },
                    "oppositeDirection": {
                        "type": "boolean",
                        "description": "Thicken in opposite direction",
                        "default": False,
                    },
                },
                "required": [
                    "documentId",
                    "workspaceId",
                    "elementId",
                    "sketchFeatureId",
                    "thickness",
                ],
            },
        ),
        Tool(
            name="get_variables",
            description=(
                "Get all variables from a Variable Studio (or Part Studio). "
                "Modern Onshape stores variables in dedicated Variable Studio "
                "elements; pass a Variable Studio elementId here to read its "
                "variables. Pass a Part Studio elementId to read the (usually "
                "empty) variables owned by that PS."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {
                        "type": "string",
                        "description": "Variable Studio (preferred) or Part Studio element ID",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="create_variable_studio",
            description=(
                "Create a Variable Studio element in a workspace. Required "
                "before set_variable on modern Onshape docs -- the legacy "
                "Part Studio /variables write path is read-only. Returns the "
                "new VS element id; use it as elementId for set_variable / "
                "get_variables."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "name": {
                        "type": "string",
                        "description": "Name for the new Variable Studio element",
                    },
                },
                "required": ["documentId", "workspaceId", "name"],
            },
        ),
        Tool(
            name="set_variable",
            description=(
                "Write or update a variable in a Variable Studio. `elementId` "
                "MUST be a Variable Studio element id (from "
                "`create_variable_studio`); writing to a Part Studio /variables "
                "endpoint 404s on modern docs. Other Part Studios in the same "
                "workspace can reference this variable as `#name` in any "
                "expression (sketch dimensions, extrude depths, etc.). Several at once "
                "with `variables`: 2 calls for any number of them."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {
                        "type": "string",
                        "description": "Variable Studio element ID (from create_variable_studio)",
                    },
                    "variables": {
                        "type": "array", "minItems": 1, "description": "Instead of name and expression",
                        "items": {"type": "object", "required": ["name", "expression"], "properties": {
                            "name": {"type": "string"}, "expression": {"type": "string"}, "description": {"type": "string"},
                            "type": {"type": "string", "enum": ["LENGTH", "ANGLE", "NUMBER", "ANY"]}}}},
                    "name": {"type": "string", "description": "Variable name (FS identifier rules)"},
                    "expression": {
                        "type": "string",
                        "description": "Variable expression (e.g., '30 mm', '0.75 in', '90 deg')",
                    },
                    "type": {
                        "type": "string",
                        "enum": ["LENGTH", "ANGLE", "NUMBER", "ANY"],
                        "description": "FeatureScript variable type. Defaults to the current type, or LENGTH for a new variable.",
                    },
                    "description": {
                        "type": "string",
                        "description": "Optional variable description",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="get_features",
            description="Get all features from a Part Studio",
            inputSchema={
                "type": "object",
                "properties": {
                    "versionId": {
                        "type": "string",
                        "description": "Read this version (/v/) instead of a workspace; workspaceId is then not needed",
                    },
                    "microversionId": {
                        "type": "string",
                        "description": "Read this microversion (/m/) instead of a workspace; exclusive with versionId",
                    },
                    "linkDocumentId": {
                        "type": "string",
                        "description": "With versionId: id of the (e.g. public) document that links to this one, granting read access through it",
                    },
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["documentId", "elementId"],
            },
        ),
        Tool(
            name="delete_feature",
            description="Delete a feature from a Part Studio or Assembly",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio or Assembly element ID"},
                    "featureId": {"type": "string", "description": "Feature ID to delete"},
                    "elementType": {
                        "type": "string",
                        "enum": ["PARTSTUDIO", "ASSEMBLY"],
                        "description": "Type of element containing the feature",
                        "default": "PARTSTUDIO",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "featureId"],
            },
        ),
        Tool(
            name="delete_feature_by_name",
            description=(
                "Delete a Part Studio feature by its display name (e.g. "
                "'Extrude 10mm', 'Sketch 1') without having to look up the "
                "feature ID first. Returns ERROR if zero or multiple features "
                "match the name so the caller can disambiguate."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Exact feature name (case-sensitive)"},
                },
                "required": ["documentId", "workspaceId", "elementId", "name"],
            },
        ),
        Tool(
            name="update_feature",
            description=(
                "Modify parameters on an existing Part Studio feature, or on a mate with elementType ASSEMBLY (for "
                "iteration: 'change the extrude depth from 10mm to 15mm', "
                "'swap the fillet radius to 2mm', 'flip oppositeDirection'). "
                "Updates are keyed by the feature's parameterId (e.g. 'depth', "
                "'radius', 'operationType', 'oppositeDirection'). For quantity "
                "params, set `expression` (\"15 mm\", \"0.5 in\", \"90 deg\"). "
                "For boolean/enum params, set `value`. Returns the standard "
                "{ok, status, feature_id, ...} contract so you can tell if the "
                "patched feature still regenerates. To change several features of one "
                "Part Studio, pass `features`: 3 calls for any number of them, and if one "
                "stops working all of them go back to what they were."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio or Assembly element ID"},
                    "elementType": {"type": "string", "enum": ["PARTSTUDIO", "ASSEMBLY"], "default": "PARTSTUDIO", "description": "Type of the element. The limits of a revolute mate are limitAxialZMin and limitAxialZMax, those of a slider limitZMin and limitZMax"},
                    "features": {"type": "array", "minItems": 1, "description": "Instead of featureId and updates, for a Part Studio", "items": {
                        "type": "object", "properties": {
                            "variable": {"type": "string", "description": "With `expression`, instead of featureId and updates: a variable typed inside this Part Studio"},
                            "expression": {"type": "string"},
                            "featureId": {"type": "string"},
                            "updates": {"type": "array", "minItems": 1, "items": {"type": "object", "required": ["parameterId"], "properties": {
                                "parameterId": {"type": "string"}, "expression": {"type": "string"}, "value": {}}}}}}},
                    "featureId": {"type": "string", "description": "ID of the feature to update"},
                    "updates": {
                        "type": "array",
                        "description": "Per-parameter patches to apply",
                        "items": {
                            "type": "object",
                            "properties": {
                                "parameterId": {"type": "string", "description": "Parameter key (e.g. 'depth')"},
                                "expression": {"type": "string", "description": "Dimensional expression (quantity params)"},
                                "value": {"description": "Literal value (enum/boolean params)"},
                            },
                            "required": ["parameterId"],
                        },
                        "minItems": 1,
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="list_documents",
            description="List documents in your Onshape account with optional filtering and sorting",
            inputSchema={
                "type": "object",
                "properties": {
                    "filterType": {
                        "type": "string",
                        "enum": ["all", "owned", "created", "shared"],
                        "description": "Filter documents by type",
                        "default": "all",
                    },
                    "sortBy": {
                        "type": "string",
                        "enum": ["name", "modifiedAt", "createdAt"],
                        "description": "Sort field",
                        "default": "modifiedAt",
                    },
                    "sortOrder": {
                        "type": "string",
                        "enum": ["asc", "desc"],
                        "description": "Sort order",
                        "default": "desc",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of documents to return",
                        "default": 20,
                    },
                },
            },
        ),
        Tool(
            name="search_documents",
            description="Search for documents by name or description",
            inputSchema={
                "type": "object",
                "properties": {
                    "query": {"type": "string", "description": "Search query string"},
                    "limit": {
                        "type": "integer",
                        "description": "Maximum number of results",
                        "default": 20,
                    },
                },
                "required": ["query"],
            },
        ),
        Tool(
            name="get_document",
            description="Get detailed information about a specific document",
            inputSchema={
                "type": "object",
                "properties": {"documentId": {"type": "string", "description": "Document ID"}},
                "required": ["documentId"],
            },
        ),
        Tool(
            name="get_document_summary",
            description="Get a comprehensive summary of a document including all workspaces and elements",
            inputSchema={
                "type": "object",
                "properties": {"documentId": {"type": "string", "description": "Document ID"}},
                "required": ["documentId"],
            },
        ),
        Tool(
            name="find_part_studios",
            description=(
                "Find Part Studio elements in a specific workspace, " "optionally filtered by name"
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "namePattern": {
                        "type": "string",
                        "description": ("Optional name pattern to filter by (case-insensitive)"),
                    },
                },
                "required": ["documentId", "workspaceId"],
            },
        ),
        Tool(
            name="get_parts",
            description="Get all parts from a Part Studio element",
            inputSchema={
                "type": "object",
                "properties": {
                    "versionId": {
                        "type": "string",
                        "description": "Read this version (/v/) instead of a workspace; workspaceId is then not needed",
                    },
                    "microversionId": {
                        "type": "string",
                        "description": "Read this microversion (/m/) instead of a workspace; exclusive with versionId",
                    },
                    "linkDocumentId": {
                        "type": "string",
                        "description": "With versionId: id of the (e.g. public) document that links to this one, granting read access through it",
                    },
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["documentId", "elementId"],
            },
        ),
        Tool(
            name="get_elements",
            description=("Get all elements (Part Studios, Assemblies, etc.) in a workspace"),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementType": {
                        "type": "string",
                        "description": (
                            "Optional filter by element type " "(e.g., 'PARTSTUDIO', 'ASSEMBLY')"
                        ),
                    },
                },
                "required": ["documentId", "workspaceId"],
            },
        ),
        Tool(
            name="get_assembly",
            description="Get assembly structure including instances and occurrences",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="copiar_documento",
            description=(
                "Copy an Onshape document (e.g. someone's public document) into a new PRIVATE "
                "document in your account, from its link. Workspace links (/w/) and bare "
                "document links copy that workspace / the main workspace. Version (/v/) and "
                "microversion (/m/) links cannot be copied as-is: Onshape only copies "
                "workspaces, and branching a version needs write access to the source. By "
                "default such links are refused with an explanation and NO API call; pass "
                "copiarWorkspacePrincipal=true to copy the main workspace instead (its current "
                "state may differ from the linked version)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "url": {
                        "type": "string",
                        "description": "Onshape document link, e.g. https://cad.onshape.com/documents/<did>/w/<wid>",
                    },
                    "novoNome": {
                        "type": "string",
                        "description": "Optional name for the copy (Onshape picks one if omitted)",
                    },
                    "copiarWorkspacePrincipal": {
                        "type": "boolean",
                        "description": "For /v/ or /m/ links: copy the main workspace instead of refusing",
                        "default": False,
                    },
                },
                "required": ["url"],
            },
        ),
        Tool(
            name="editar_documento",
            description=(
                "Edit the name and/or description of an existing Onshape document you can "
                "edit (e.g. to record team and source link after creation). Only the fields "
                "given change. Never use it on a source document you were asked to keep read-only."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "nome": {"type": "string", "description": "New document name"},
                    "descricao": {"type": "string", "description": "New document description"},
                },
                "required": ["documentId"],
            },
        ),
        Tool(
            name="create_document",
            description=(
                "Create a new Onshape document. Returns the documentId AND the main workspaceId "
                "AND the default Part Studio elementId in one shot — no need to follow up with "
                "get_document_summary + find_part_studios before you start building."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name for the new document"},
                    "description": {
                        "type": "string",
                        "description": "Optional description for the document",
                    },
                    "isPublic": {
                        "type": "boolean",
                        "description": "Whether the document should be public",
                        "default": False,
                    },
                },
                "required": ["name"],
            },
        ),
        Tool(
            name="delete_document",
            description=(
                "Move an Onshape document to the trash. Irreversible via the "
                "API; intended for cleanup of throwaway docs created by an "
                "agent (test/iteration runs). Returns {ok, status, document_id}."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID to delete"},
                },
                "required": ["documentId"],
            },
        ),
        Tool(
            name="create_part_studio",
            description=(
                "Create a new Part Studio in an existing document. Returns the "
                "new Part Studio's elementId AND a list of other Part Studios "
                "in the same workspace (so callers don't accidentally target "
                "the empty default 'Part Studio 1' that most fresh Onshape "
                "documents ship with). Prefer this tool's returned elementId "
                "over re-enumerating via find_part_studios."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "name": {"type": "string", "description": "Name for the new Part Studio"},
                },
                "required": ["documentId", "workspaceId", "name"],
            },
        ),
        # === Assembly Tools ===
        Tool(
            name="create_assembly",
            description="Create a new Assembly in an existing document",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "name": {"type": "string", "description": "Name for the new Assembly"},
                },
                "required": ["documentId", "workspaceId", "name"],
            },
        ),
        Tool(
            name="add_assembly_instance",
            description="Add a part or sub-assembly instance to an assembly",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "partStudioElementId": {
                        "type": "string",
                        "description": "Element ID of the Part Studio or Assembly to instance",
                    },
                    "partId": {
                        "type": "string",
                        "description": "Optional specific part ID. If omitted, instances entire Part Studio.",
                    },
                    "isAssembly": {
                        "type": "boolean",
                        "description": "Whether to instance an assembly (vs a part studio)",
                        "default": False,
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "partStudioElementId"],
            },
        ),
        Tool(
            name="test_variable",
            description=(
                "Prove that a model follows a variable: tries each value, "
                "compares every solid body with the current value (moved, "
                "resized, volume, face count, features not OK) and restores the "
                "original. Use it after building anything parametric, with a "
                "value on each side of the current one. `same_shape: false` is "
                "expected for a variable that sizes the part and a defect for "
                "one that only moves it."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "variableStudioId": {"type": "string", "description": "Variable Studio element ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID to measure"},
                    "name": {"type": "string", "description": "Variable name"},
                    "values": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "description": "Expressions to try, e.g. [\"9 in\", \"15 in\"]",
                    },
                },
                "required": ["documentId", "workspaceId", "variableStudioId", "elementId", "name", "values"],
            },
        ),
        Tool(
            name="set_part_properties",
            description=(
                "Set the name of a part and/or its material. The material is "
                "copied from a part that already has it (`materialFrom`)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "partId": {"type": "string", "description": "Part ID (from get_parts)"},
                    "name": {"type": "string", "description": "New part name"},
                    "materialFrom": {
                        "type": "object",
                        "description": "Part to copy the material from",
                        "properties": {
                            k: {"type": "string"}
                            for k in ("documentId", "workspaceId", "elementId", "partId")
                        },
                        "required": ["documentId", "workspaceId", "elementId", "partId"],
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "partId"],
            },
        ),
        Tool(
            name="add_assembly_instances",
            description=(
                "Insert several parts in an assembly and place each one, in one call. "
                "A part goes in at its Part Studio position; then it rotates (degrees) "
                "about the point `rotateAbout` (default: the origin) and moves by "
                "translateX/Y/Z. Use it for the copies of a part. Costs 2 API calls for any "
                "number of parts. A part of a library also needs documentId and versionId "
                "(from find_library_parts)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "instances": {"type": "array", "minItems": 1, "items": {
                        "type": "object", "properties": _INSTANCE, "required": ["partStudioElementId"]}},
                },
                "required": ["documentId", "workspaceId", "elementId", "instances"],
            },
        ),
        Tool(
            name="create_mate_relation",
            description=(
                "Couple the motion of two mates. LINEAR: two sliders, such as the stages of a "
                "cascade elevator (ratio 1, reverse true: without it the second one goes down when "
                "the first goes up). GEAR: two revolutes. RACK_AND_PINION: a revolute and "
                "a slider, such as sprocket and chain. SCREW: one cylindrical."
            ),
            inputSchema=_element_schema("Assembly", {
                "type": {"type": "string", "enum": ["LINEAR", "GEAR", "RACK_AND_PINION", "SCREW"]},
                "mates": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 2,
                          "description": "Mate names or feature IDs"},
                "ratio": {"type": "number", "description": "LINEAR and GEAR. Default 1."},
                "distancePerTurn": {**_LENGTH, "description": "RACK_AND_PINION and SCREW: travel per turn. Bare = mm."},
                "reverse": {"type": "boolean"},
                "name": {"type": "string"},
            }, ["type", "mates"]),
        ),
        Tool(
            name="create_mate_group",
            description="Lock instances to each other where they are now. Use one group per rigid set, instead of many fastened mates.",
            inputSchema=_element_schema("Assembly", {
                "instanceIds": {"type": "array", "items": {"type": "string"}, "minItems": 2},
                "name": {"type": "string"},
            }, ["instanceIds"]),
        ),
        Tool(
            name="get_mate_values",
            description="Current position of each mate that moves, in mm and degrees.",
            inputSchema=_element_schema("Assembly", {}, []),
        ),
        Tool(
            name="move_mates",
            description=(
                "Put mates at a position and leave them there. Works with limits on and refuses a "
                "value past them. Mates driven by a relation follow; do not list them."
            ),
            inputSchema=_element_schema("Assembly", {
                "position": {"type": "object", "additionalProperties": _LENGTH,
                             "description": 'Mate name or ID -> value, e.g. {"Stage 1": "385 mm"} or {"Arm": "90 deg"}. Bare = mm for a slider, degrees for a revolute.'},
                "view": {"type": "string", "description": "Image after the move: iso, right, front... 1 more call."},
            }, ["position"]),
        ),
        Tool(
            name="check_motion",
            description=(
                "Prove that a mechanism works along its travel: goes to each position, looks for "
                "solids that overlap, measures the size of the assembly (compare it with the height "
                "and extension limits) and puts everything back. Pass both ends and one middle point."
            ),
            inputSchema=_element_schema("Assembly", {
                "positions": {"type": "array", "minItems": 1, "maxItems": 12,
                              "items": {"type": "object", "additionalProperties": _LENGTH},
                              "description": "Each item as in move_mates"},
                "toleranceMm": {"type": "number", "description": "Overlap to ignore. Default 0.1."},
                "view": {"type": "string", "description": "Image at each position: iso, right, front... 1 more call for each."},
                "overlaps": {"type": "boolean", "description": "false: only move, and take the images. 4 calls (6 with limits), and 2 for each position. Default true, which also reads the solid of every part."},
            }, ["positions"]),
        ),
        Tool(
            name="get_assembly_report",
            description="Mass, center of mass, part list with quantities, parts without mass and mates not OK, at any depth.",
            inputSchema=_element_schema("Assembly", {}, []),
        ),
        Tool(
            name="find_library_parts",
            description=(
                "Look in ONE document that the user pointed to, such as a COTS library, for parts to "
                "insert. Returns the ids that add_assembly_instances takes. Pass elementId to read "
                "the configuration options of a tab."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Library document ID"},
                    "query": {"type": "string", "description": "Words that must all be in the part or tab name"},
                    "versionId": {"type": "string", "description": "Default: the newest version"},
                    "elementId": {"type": "string", "description": "Read only this tab, and its configuration"},
                },
                "required": ["documentId"],
            },
        ),
        Tool(
            name="find_cots",
            description=(
                "Search the FRCDesign.org parts library (FRCDesignApp): motors, gearboxes, bearing blocks, "
                "sprockets, chain, tube plugs, bolts. Costs no Onshape call. Returns what add_assembly_instances "
                "takes. If hasOptions, or for a partId, call find_library_parts with elementId."
            ),
            inputSchema={"type": "object", "required": ["query"], "properties": {
                "query": {"type": "string", "description": "Words that must all match, e.g. 'wcp inline bearing'"}}},
        ),
        Tool(
            name="read_component",
            description=(
                "Measure a library part once and give it a name, so that generate_set can place it in a hole. 1 call the first time, "
                "none after. Take the ids from find_cots, and partId and configuration from find_library_parts with elementId. Without partId or isAssembly it measures the whole Part Studio. Several parts to read: try one first."
            ),
            inputSchema={"type": "object", "required": ["name", "documentId", "versionId", "partStudioElementId"], "properties": {
                "name": {"type": "string", "description": "Such as 'gear 20dp 40t 1/2 hex'"},
                "documentId": {"type": "string"}, "versionId": {"type": "string"}, "partStudioElementId": {"type": "string"},
                "partId": {"type": "string"}, "isAssembly": {"type": "boolean"},
                "configuration": {"type": "string", "description": "id=value;id=value"},
                "axis": {"type": "string", "enum": ["x", "y", "z"], "description": "Leave out for round parts: it is found from the size"},
                "seat": {"type": "string", "enum": ["bottom", "origin"],
                         "description": "What `z` of the set places: the lowest end (default), or the origin, such as the mounting face of a motor"},
                "fits": {**_LENGTH, "description": "Hole that takes the part, such as 1.125 in for a bearing with a flange"},
                "bore": {**_LENGTH, "description": "Its own hole, for the check of parts in the same place"},
            }},
        ),
        Tool(
            name="plan_transmission",
            description=(
                "Center distances, ratio and shaft positions of gears, belts and chains. Costs no Onshape call. Put `shafts_mm` in the "
                "hole groups of generate_set. Each stage turns the shaft of the next one. It does not check strength or stock."
            ),
            inputSchema={"type": "object", "required": ["stages"], "properties": {
                "stages": {"type": "array", "minItems": 1, "items": {"type": "object", "required": ["type"], "properties": {
                    "type": {"type": "string", "enum": ["gear", "belt", "chain"]},
                    "driver": {"type": "integer"}, "driven": {"type": "integer"},
                    "ratio": {"type": "number", "description": "Instead of driver and driven: it picks the teeth. Over 1 is slower"},
                    "teeth": {"type": "array", "items": {"type": "integer"}, "description": "Sizes the vendor has, for `ratio`. Default 12 to 72"},
                    "dp": {"type": "number", "description": "Gears. Default 20"},
                    "pitch": {**_LENGTH, "description": "Belts. Default 5 mm"},
                    "size": {"type": "string", "enum": ["25", "35"], "description": "Chain. Default 25"},
                    "loop": {"type": "integer", "description": "Teeth of the belt, or links of the chain"},
                    "center": {**_LENGTH, "description": "About how far, when `loop` is not given: it picks the nearest loop"},
                    "angle": {"type": "number", "description": "Direction of the next shaft, degrees from +X. Default 0"},
                }}},
                "start": {"type": "array", "description": "[x, y] of the first shaft. Default the origin"},
                "bearing": {**_LENGTH, "description": "Bearing hole. Default 1.125 in"},
                "rpm": {"type": "number", "description": "Speed of the first shaft"},
            }},
        ),
        Tool(
            name="set_part_colors",
            description="Paint parts of a Part Studio. Assemblies follow. New parts get random colors: paint them before delivery.",
            inputSchema=_element_schema("Part Studio", {
                "colors": {"type": "object", "additionalProperties": {"type": "string"},
                           "description": 'Part ID -> color, e.g. {"JHD": "#C8CBD0"}'},
            }, ["colors"]),
        ),
        Tool(
            name="create_mirror",
            description="Mirror bodies or features about a plane or flat face, such as the other side of a mechanism.",
            inputSchema=_element_schema("Part Studio", {
                "plane": {"type": "string", "description": "Face ID or feature ID of a plane, or Front/Top/Right"},
                "bodyIds": {"type": "array", "items": {"type": "string"}, "description": "Bodies to mirror"},
                "featureIds": {"type": "array", "items": {"type": "string"}, "description": "Or features to repeat on the other side"},
                "operationType": {"type": "string", "enum": ["NEW", "ADD", "REMOVE", "INTERSECT"], "description": "For bodies. Default NEW."},
                "name": {"type": "string"},
            }, ["plane"]),
        ),
        Tool(
            name="assemble_mechanism",
            description=(
                "Build a mechanism in an assembly in one command: insert the parts in place, delete old ones, lock the rigid sets in "
                "groups, join them with mates that already have their limits, and move it through `positions` with an image of each one. "
                "First call: a free plan, with the cost of each step, warnings and the free overlap check of check_plan. After the person "
                "approves, call again with the same input and `create: true`. It costs 1 call for all the parts, 1 for all the deletes and moves, 1 "
                "for each group and 3 for each mate. When it stops midway, call again with the same input and the `done` of the answer "
                "as `resume`. Parts of `insert` have a `key`; groups and mates take keys or ids of instances. The first part of a mate "
                "moves and the second stays. Name the anchor of a connector on a hole or shaft (MID_AXIS_POINT): it saves 2 calls. "
                "With `subassemblies`, each rigid set becomes an assembly of its own, which moves and is replaced as one piece: 3 calls each. "
                "A mate names the part inside it; a group names the whole subassembly."
            ),
            inputSchema=_element_schema("Assembly", {
                "insert": {"type": "array", "items": {"type": "object", "required": ["key", "partStudioElementId"],
                                                      "properties": {"key": {"type": "string"}, **_INSTANCE}}},
                "subassemblies": {"type": "array", "description": "Name them as 0210-A-Base, 0220-A-Braço", "items": {
                    "type": "object", "required": ["name", "insert"], "properties": {
                        "name": {"type": "string"},
                        "insert": {"type": "array", "minItems": 1, "description": "Placed as in the main assembly. The first one is fixed inside, or the one with `fixed`",
                                   "items": {"type": "object", "required": ["key", "partStudioElementId"],
                                             "properties": {"key": {"type": "string"}, **_INSTANCE}}}}}},
                "delete": {**_IDS, "description": "Instances to take out, after the insert"},
                "move": {"type": "array", "description": "Instances that change place, from where they are now. A member of a group may drag the others", "items": {
                    "type": "object", "properties": {"instanceId": {"type": "string"}, **_PLACE}, "required": ["instanceId"]}},
                "groups": {"type": "array", "items": {"type": "object", "required": ["name", "members"], "properties": {
                    "name": {"type": "string"}, "members": {**_IDS, "minItems": 2}}}},
                "mates": {"type": "array", "items": {
                    "type": "object", "required": ["name", "type", "first", "second", "firstFaceId", "secondFaceId"], "properties": {
                        "name": {"type": "string"}, "type": {"type": "string", "enum": list(_JOINTS)},
                        "first": {"type": "string"}, "second": {"type": "string"},
                        "firstFaceId": {"type": "string"}, "secondFaceId": {"type": "string"}, **_MATE_OPTIONS,
                        **{f"{side}Offset{a}": _LENGTH for side in ("first", "second") for a in "XYZ"},
                        "minLimit": {**_LENGTH, "description": "Degrees for REVOLUTE, mm for the others"}, "maxLimit": _LENGTH}}},
                "positions": {"type": "array", "items": {"type": "object"},
                              "description": "Mate name to value, such as {\"Giro\": \"-118 deg\"}. It goes back at the end"},
                "view": {"type": "string", "description": "Image at each position, or at the end: iso, right, top..."},
                "screws": {"type": "array", "items": {"type": "object"}, "description": "For the check only, as in check_plan"},
                "ignore": {**_IDS, "description": "Instances to leave out of the check, such as the swerve modules themselves"},
                "swerve": _SWERVE,
                "create": {"type": "boolean", "default": False},
                "resume": {"type": "object", "description": "`done` of the answer that stopped midway"},
            }, []),
        ),
        Tool(
            name="check_plan",
            description=(
                "Check a plan against the real shapes of an assembly BEFORE anything is created: overlaps, screws whose holes do not "
                "line up, and heads or nuts without room. Free: it uses only what the plugin remembers, and says in `not_remembered` "
                "how many calls the rest costs (`readMissing: true` spends them). Pass one or more of: `set` and `belts`, the same input "
                "of generate_set and generate_belts; `solids`, simple contours; `insert`, as in add_assembly_instances; `move`, a turn "
                "and a shift from where the part is now; `screws`. `remove` leaves out parts that will be deleted. Without elementId it "
                "compares only the parts of the plan with each other. Parts that already exist are not compared with each other: that "
                "is check_assembly_interference. Bare numbers are mm. It does not check strength, belts against pulleys that they wrap (put those in "
                "`ignore`), or a mechanism that moves."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string"}, "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "set": {"type": "object"}, "belts": {"type": "object"},
                    "solids": {"type": "array", "items": {"type": "object", "required": ["name", "z"], "properties": {
                        "name": {"type": "string"}, "plane": {"type": "string", "enum": list(PLANES)},
                        "z": {"type": "array", "minItems": 2, "maxItems": 2, "description": "From and to, along the normal of the plane"},
                        **_CONTOUR, "holes": {"type": "array", "items": {"type": "object", "properties": _CONTOUR}}}}},
                    "insert": {"type": "array", "items": {"type": "object", "properties": {"key": {"type": "string"}, **_INSTANCE},
                                                          "required": ["partStudioElementId"]}},
                    "move": {"type": "array", "items": {"type": "object", "properties": {"instanceId": {"type": "string"}, **_PLACE},
                                                        "required": ["instanceId"]}},
                    "screws": {"type": "array", "items": {"type": "object", "required": ["size", "length", "at", "direction"], "properties": {
                        "name": {"type": "string"}, "size": {"type": "string", "enum": list(SCREWS)}, "length": {"type": ["number", "string"]},
                        "at": {"type": "array", "minItems": 3, "maxItems": 3, "description": "World point under the head"},
                        "direction": {"type": "array", "minItems": 3, "maxItems": 3, "description": "From the head to the tip"},
                        "into": {**_IDS, "description": "Parts with the thread: ids of instances or names in the plan"},
                        "nutAt": {"type": ["number", "string"], "description": "From the head to the nut"},
                        "access": {"type": ["number", "string"], "description": "Free length for the tool above the head"},
                        "headDiameter": {"type": ["number", "string"], "description": "Default: socket cap"},
                        "headHeight": {"type": ["number", "string"]}}}},
                    "swerve": _SWERVE,
                    "remove": _IDS, "ignore": _IDS,
                    "readMissing": {"type": "boolean", "description": "Spend the calls for what is not remembered. Default false"},
                    "toleranceMm": {"type": "number", "default": 0.1},
                },
            },
        ),
        Tool(
            name="use_template",
            description=(
                "Copy a ready part of the team to the document of the robot, with other measures. Without `template` it lists the templates "
                "and their measures, for free. With `template` and `measures` it shows a free plan; after the person approves, call again with "
                "the same input and `create: true`: 1 call for the copy and 3 for all the measures. `register: true` adds a Part Studio to the list, "
                "for 1 call: its measures are the variables typed inside it. The person renames the new tab by hand."
            ),
            inputSchema={"type": "object", "properties": {
                "template": {"type": "string", "description": "Name in the list, such as 'cantoneira'"},
                "measures": {"type": "object", "description": "Only what changes: {\"largura\": \"50 mm\"}. A bare number is mm or degrees"},
                "documentId": {"type": "string", "description": "Where the copy goes. With `register`, where the template is"},
                "workspaceId": {"type": "string"},
                "elementId": {"type": "string", "description": "With `register`, the Part Studio. With `create`, a copy that is already there, to finish it"},
                "register": {"type": "boolean"}, "note": {"type": "string", "description": "What it is for, with `register`"},
                "create": {"type": "boolean", "default": False},
            }},
        ),
        Tool(
            name="plan_hardware",
            description=(
                "Choose the screws and nuts of an assembly from the real shapes of its parts: finds round holes in line through parts that "
                "touch, picks the size, a commercial length, the side of the head and a lock or a low nut that fit, and answers with a table, "
                "and with `assemble`, ready for assemble_mechanism. Free: it uses what the plugin remembers, and `not_remembered` says "
                "what is missing (`readMissing: true` spends the calls). Sizes: #10-32 and 1/4-20, button head, through holes. It warns about holes "
                "that do not line up, holes without a pair, and screws with less than 1 mm of room. Run it once for each rigid set, with `only`. "
                "It checks the position of now: a mechanism that moves still needs check_motion. It does not check strength."
            ),
            inputSchema=_element_schema("Assembly", {
                "only": {**_IDS, "description": "Instances to join. Default: the whole assembly. The others still count as obstacles"},
                "ignore": {**_IDS, "description": "Instances whose holes do not get a screw"},
                "threaded": {**_IDS, "description": "Instances whose holes have a thread, such as a motor. Holes of 0.159 and 0.201 in are taken as tapped"},
                "groupWith": {"type": "string", "description": "Instance that holds the screws in the group. Default: the part with more screws"},
                "name": {"type": "string", "description": "Name of the group"},
                "readMissing": {"type": "boolean", "description": "Spend the calls for what is not remembered. Default false"},
            }, []),
        ),
        Tool(
            name="set_api_balance",
            description=(
                "Record the calls the person says are spent in the year (My Account > Developer), and the ceiling of the plan they "
                "approved. After that every tool refuses to go past either. Write only numbers the person gave or approved in this "
                "conversation: never raise a ceiling by yourself. Costs no calls."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "used": {"type": "integer", "description": "Calls spent in the year, read in Onshape"},
                    "limit": {"type": "integer", "description": "Calls allowed in the year. Default 2500"},
                    "renewsOn": {"type": "string", "description": "Day the quota renews, YYYY-MM-DD, if known"},
                    "plan": {"type": "string", "description": "Name of the approved plan"},
                    "planCalls": {"type": "integer", "description": "Calls the person approved for it, counted from now"},
                    "endPlan": {"type": "boolean", "description": "The plan is over: take its ceiling away"},
                },
            },
        ),
        Tool(
            name="get_api_usage",
            description="Onshape API calls made by this plugin, and the annual limit of each plan. Costs no call.",
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="check_part_studio",
            description=(
                "Delivery check of a Part Studio: features not OK, default or test names, "
                "suppressed features, number of parts, part names, materials, and hole "
                "diameters against the FRC table. Also returns volume, area and box of each part "
                "and one iso image. Run it once, at the end, instead of a check after each "
                "feature. 5 calls."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "expectedParts": {"type": "integer", "description": "Number of distinct parts in the plan"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="delete_instance",
            description="Delete one or more instances from an assembly, in 1 call. The parts themselves are not touched.",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "instanceId": {"type": "string", "description": "Instance ID (from get_assembly)"},
                    "instanceIds": {"type": "array", "items": {"type": "string"}, "minItems": 1,
                                    "description": "Several at once, instead of instanceId"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="transform_instance",
            description="Apply a RELATIVE transform to an assembly instance. Translations: bare numbers = mm; strings like \"20 mm\" / \"0.5 in\" for explicit units. Rotations: degrees. Note: fails on fixed/grounded instances — use get_assembly_positions to check the 'fixed' flag first.",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "instanceId": {"type": "string", "description": "Instance ID to transform"},
                    "translateX": {"type": ["number", "string"], "description": "X translation. Bare numbers = mm; strings like \"10 mm\" / \"0.5 in\" respected.", "default": 0},
                    "translateY": {"type": ["number", "string"], "description": "Y translation. Bare = mm; unit-strings respected.", "default": 0},
                    "translateZ": {"type": ["number", "string"], "description": "Z translation. Bare = mm; unit-strings respected.", "default": 0},
                    "rotateX": {"type": "number", "description": "X rotation in degrees", "default": 0},
                    "rotateY": {"type": "number", "description": "Y rotation in degrees", "default": 0},
                    "rotateZ": {"type": "number", "description": "Z rotation in degrees", "default": 0},
                },
                "required": ["documentId", "workspaceId", "elementId", "instanceId"],
            },
        ),
        Tool(
            name="create_fastened_mate",
            description="Create a fastened (rigid) mate between two assembly instances. Requires face IDs from Part Studio body details to place mate connectors on specific faces. Optional offsets shift connectors from face centers (in the face's local XY plane + Z along normal).",
            inputSchema={
                "type": "object",
                "properties": {
                    **_MATE_OPTIONS,
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "name": {"type": "string", "description": "Mate name", "default": "Fastened mate"},
                    "firstInstanceId": {"type": "string", "description": "First instance ID"},
                    "secondInstanceId": {"type": "string", "description": "Second instance ID"},
                    "firstFaceId": {"type": "string", "description": "Face deterministic ID on the first instance (from body details)"},
                    "secondFaceId": {"type": "string", "description": "Face deterministic ID on the second instance (from body details)"},
                    "firstOffsetX": {"type": ["number", "string"], "description": "First connector X offset from face center. Bare = mm; unit-strings respected.", "default": 0},
                    "firstOffsetY": {"type": ["number", "string"], "description": "First connector Y offset from face center. Bare = mm; unit-strings respected.", "default": 0},
                    "firstOffsetZ": {"type": ["number", "string"], "description": "First connector Z offset (along face normal). Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetX": {"type": ["number", "string"], "description": "Second connector X offset from face center. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetY": {"type": ["number", "string"], "description": "Second connector Y offset from face center. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetZ": {"type": ["number", "string"], "description": "Second connector Z offset (along face normal). Bare = mm; unit-strings respected.", "default": 0},
                },
                "required": ["documentId", "workspaceId", "elementId", "firstInstanceId", "secondInstanceId", "firstFaceId", "secondFaceId"],
            },
        ),
        Tool(
            name="create_revolute_mate",
            description="Create a revolute (rotation) mate between two assembly instances. The first instance rotates relative to the second around the mate connector Z-axis. Requires face IDs from Part Studio body details. Optional offsets shift connectors from face centers.",
            inputSchema={
                "type": "object",
                "properties": {
                    **_MATE_OPTIONS,
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "name": {"type": "string", "description": "Mate name", "default": "Revolute mate"},
                    "firstInstanceId": {"type": "string", "description": "First instance ID"},
                    "secondInstanceId": {"type": "string", "description": "Second instance ID"},
                    "firstFaceId": {"type": "string", "description": "Face deterministic ID on the first instance"},
                    "secondFaceId": {"type": "string", "description": "Face deterministic ID on the second instance"},
                    "minLimit": {"type": "number", "description": "Optional minimum rotation limit in degrees"},
                    "maxLimit": {"type": "number", "description": "Optional maximum rotation limit in degrees"},
                    "firstOffsetX": {"type": ["number", "string"], "description": "First connector X offset. Bare numbers = mm; strings like \"10 mm\" / \"0.5 in\" respected.", "default": 0},
                    "firstOffsetY": {"type": ["number", "string"], "description": "First connector Y offset. Bare = mm; unit-strings respected.", "default": 0},
                    "firstOffsetZ": {"type": ["number", "string"], "description": "First connector Z offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetX": {"type": ["number", "string"], "description": "Second connector X offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetY": {"type": ["number", "string"], "description": "Second connector Y offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetZ": {"type": ["number", "string"], "description": "Second connector Z offset. Bare = mm; unit-strings respected.", "default": 0},
                },
                "required": ["documentId", "workspaceId", "elementId", "firstInstanceId", "secondInstanceId", "firstFaceId", "secondFaceId"],
            },
        ),
        Tool(
            name="create_slider_mate",
            description="Create a slider (linear motion) mate between two assembly instances. The first instance slides relative to the second — positive travel moves the first instance along the face normal direction away from the second. Swap instance order to reverse slide direction. Requires face IDs from Part Studio body details. Optional offsets shift connectors from face centers.",
            inputSchema={
                "type": "object",
                "properties": {
                    **_MATE_OPTIONS,
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "name": {"type": "string", "description": "Mate name", "default": "Slider mate"},
                    "firstInstanceId": {"type": "string", "description": "First instance ID"},
                    "secondInstanceId": {"type": "string", "description": "Second instance ID"},
                    "firstFaceId": {"type": "string", "description": "Face deterministic ID on the first instance"},
                    "secondFaceId": {"type": "string", "description": "Face deterministic ID on the second instance"},
                    "minLimit": {"type": ["number", "string"], "description": "Optional minimum travel limit. Bare = mm; unit-strings respected."},
                    "maxLimit": {"type": ["number", "string"], "description": "Optional maximum travel limit. Bare = mm; unit-strings respected."},
                    "firstOffsetX": {"type": ["number", "string"], "description": "First connector X offset. Bare numbers = mm; strings like \"10 mm\" / \"0.5 in\" respected.", "default": 0},
                    "firstOffsetY": {"type": ["number", "string"], "description": "First connector Y offset. Bare = mm; unit-strings respected.", "default": 0},
                    "firstOffsetZ": {"type": ["number", "string"], "description": "First connector Z offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetX": {"type": ["number", "string"], "description": "Second connector X offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetY": {"type": ["number", "string"], "description": "Second connector Y offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetZ": {"type": ["number", "string"], "description": "Second connector Z offset. Bare = mm; unit-strings respected.", "default": 0},
                },
                "required": ["documentId", "workspaceId", "elementId", "firstInstanceId", "secondInstanceId", "firstFaceId", "secondFaceId"],
            },
        ),
        Tool(
            name="create_cylindrical_mate",
            description="Create a cylindrical (slide + rotate) mate between two assembly instances. The first instance slides and rotates relative to the second along the mate connector Z-axis. Requires face IDs from Part Studio body details. Optional offsets shift connectors from face centers.",
            inputSchema={
                "type": "object",
                "properties": {
                    **_MATE_OPTIONS,
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "name": {"type": "string", "description": "Mate name", "default": "Cylindrical mate"},
                    "firstInstanceId": {"type": "string", "description": "First instance ID"},
                    "secondInstanceId": {"type": "string", "description": "Second instance ID"},
                    "firstFaceId": {"type": "string", "description": "Face deterministic ID on the first instance"},
                    "secondFaceId": {"type": "string", "description": "Face deterministic ID on the second instance"},
                    "minLimit": {"type": ["number", "string"], "description": "Optional minimum axial travel limit. Bare = mm; unit-strings respected."},
                    "maxLimit": {"type": ["number", "string"], "description": "Optional maximum axial travel limit. Bare = mm; unit-strings respected."},
                    "firstOffsetX": {"type": ["number", "string"], "description": "First connector X offset. Bare numbers = mm; strings like \"10 mm\" / \"0.5 in\" respected.", "default": 0},
                    "firstOffsetY": {"type": ["number", "string"], "description": "First connector Y offset. Bare = mm; unit-strings respected.", "default": 0},
                    "firstOffsetZ": {"type": ["number", "string"], "description": "First connector Z offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetX": {"type": ["number", "string"], "description": "Second connector X offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetY": {"type": ["number", "string"], "description": "Second connector Y offset. Bare = mm; unit-strings respected.", "default": 0},
                    "secondOffsetZ": {"type": ["number", "string"], "description": "Second connector Z offset. Bare = mm; unit-strings respected.", "default": 0},
                },
                "required": ["documentId", "workspaceId", "elementId", "firstInstanceId", "secondInstanceId", "firstFaceId", "secondFaceId"],
            },
        ),
        Tool(
            name="create_mate_connector",
            description="Create an explicit mate connector on a face of an assembly instance. The connector is placed at the face center with its Z-axis along the face normal. Offsets are in the connector's LOCAL coordinate system (X/Y in-plane, Z along normal). Flipping the Z-axis also reverses the other axes via the right-hand rule, which affects how offset translations map to world space.",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "instanceId": {"type": "string", "description": "Instance ID to attach the connector to"},
                    "faceId": {"type": "string", "description": "Face deterministic ID (from Part Studio body details)"},
                    "name": {"type": "string", "description": "Mate connector name", "default": "Mate connector"},
                    "flipPrimary": {"type": "boolean", "description": "Flip the primary (Z) axis direction", "default": False},
                    "secondaryAxisType": {
                        "type": "string",
                        "enum": ["PLUS_X", "PLUS_Y", "MINUS_X", "MINUS_Y"],
                        "description": "Reorient secondary axis",
                        "default": "PLUS_X",
                    },
                    "offsetX": {"type": ["number", "string"], "description": "X offset from face center. Bare = mm; unit-strings respected.", "default": 0},
                    "offsetY": {"type": ["number", "string"], "description": "Y offset from face center. Bare = mm; unit-strings respected.", "default": 0},
                    "offsetZ": {"type": ["number", "string"], "description": "Z offset (along face normal) from face center. Bare = mm; unit-strings respected.", "default": 0},
                },
                "required": ["documentId", "workspaceId", "elementId", "instanceId", "faceId"],
            },
        ),
        # === Sketch Tools ===
        Tool(
            name="create_sketch_circle",
            description=(
                "Create a circular sketch. Pass either `plane` (Front/Top/Right) or "
                "`faceId` (from `list_entities`) to choose the sketch surface. "
                "`faceId` wins when both are given."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Sketch name", "default": "Sketch"},
                    "plane": {
                        "type": "string",
                        "enum": ["Front", "Top", "Right"],
                        "description": "Standard datum plane. Defaults to Front if neither plane nor faceId is given.",
                    },
                    "faceId": {
                        "type": "string",
                        "description": "Deterministic ID of an existing face to sketch on (get from `list_entities`). Mutually exclusive with `plane`; wins if both given.",
                    },
                    "center": {
                        "type": "array",
                        "items": {"type": ["number", "string"]},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "Center point [x, y]. Bare numbers are mm; use \"10 mm\" / \"0.5 in\" for explicit units. Preferred over centerX/centerY.",
                    },
                    "centerX": {"type": ["number", "string"], "description": "Center X (bare=mm). Legacy; prefer `center`.", "default": 0},
                    "centerY": {"type": ["number", "string"], "description": "Center Y (bare=mm). Legacy; prefer `center`.", "default": 0},
                    "radius": {"type": ["number", "string"], "description": "Radius. Bare=mm; use \"5 mm\" / \"0.125 in\" for explicit units."},
                    "variableRadius": {
                        "type": "string",
                        "description": (
                            "Optional variable-table name to drive the radius parametrically. "
                            "Emits a RADIUS dimensional constraint with expression `#<name>` "
                            "so a later set_variable call resizes the hole without touching "
                            "this sketch."
                        ),
                    },
                    "variableCenter": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": (
                            "Optional [x_var, y_var] variable names. Emits HORIZONTAL + "
                            "VERTICAL DISTANCE constraints from the sketch origin to the "
                            "circle center, driven by `#x_var` / `#y_var`."
                        ),
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "radius"],
            },
        ),
        Tool(
            name="create_sketch_line",
            description=(
                "Create a line sketch. Pass either `plane` (Front/Top/Right) or "
                "`faceId` (from `list_entities`) to choose the sketch surface. "
                "`faceId` wins when both are given."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Sketch name", "default": "Sketch"},
                    "plane": {
                        "type": "string",
                        "enum": ["Front", "Top", "Right"],
                        "description": "Standard datum plane. Defaults to Front if neither plane nor faceId is given.",
                    },
                    "faceId": {
                        "type": "string",
                        "description": "Deterministic ID of an existing face to sketch on (get from `list_entities`). Mutually exclusive with `plane`; wins if both given.",
                    },
                    "startPoint": {
                        "type": "array",
                        "items": {"type": ["number", "string"]},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "Start point [x, y]. Bare numbers are mm; use \"10 mm\" / \"0.5 in\" for explicit units.",
                    },
                    "endPoint": {
                        "type": "array",
                        "items": {"type": ["number", "string"]},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "End point [x, y]. Same convention as startPoint.",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "startPoint", "endPoint"],
            },
        ),
        Tool(
            name="create_sketch_arc",
            description=(
                "Create an arc sketch. Pass either `plane` (Front/Top/Right) or "
                "`faceId` (from `list_entities`) to choose the sketch surface. "
                "`faceId` wins when both are given."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Sketch name", "default": "Sketch"},
                    "plane": {
                        "type": "string",
                        "enum": ["Front", "Top", "Right"],
                        "description": "Standard datum plane. Defaults to Front if neither plane nor faceId is given.",
                    },
                    "faceId": {
                        "type": "string",
                        "description": "Deterministic ID of an existing face to sketch on (get from `list_entities`). Mutually exclusive with `plane`; wins if both given.",
                    },
                    "center": {
                        "type": "array",
                        "items": {"type": ["number", "string"]},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "Center point [x, y]. Bare numbers are mm; use \"10 mm\" / \"0.5 in\" for explicit units. Preferred over centerX/centerY.",
                    },
                    "centerX": {"type": ["number", "string"], "description": "Center X (bare=mm). Legacy; prefer `center`.", "default": 0},
                    "centerY": {"type": ["number", "string"], "description": "Center Y (bare=mm). Legacy; prefer `center`.", "default": 0},
                    "radius": {"type": ["number", "string"], "description": "Radius. Bare=mm; use \"5 mm\" / \"0.125 in\" for explicit units."},
                    "variableRadius": {
                        "type": "string",
                        "description": (
                            "Optional variable-table name to drive the arc radius parametrically. "
                            "Emits a RADIUS constraint with expression `#<name>`."
                        ),
                    },
                    "variableCenter": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": (
                            "Optional [x_var, y_var] variable names. HORIZONTAL + VERTICAL "
                            "DISTANCE constraints from sketch origin to arc center."
                        ),
                    },
                    "startAngle": {
                        "type": ["number", "string"],
                        "description": (
                            "Start angle. Bare number = DEGREES (0 = positive X, "
                            "the CAD convention); pass \"45 deg\" or \"1.5 rad\" "
                            "for explicit units. Bare radians will NOT be detected — "
                            "use the string form to avoid silent near-zero arcs."
                        ),
                        "default": 0,
                    },
                    "endAngle": {
                        "type": ["number", "string"],
                        "description": (
                            "End angle. Bare number = DEGREES; "
                            "pass \"180 deg\" or \"3.14 rad\" for explicit units."
                        ),
                        "default": 180,
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "radius"],
            },
        ),
        Tool(
            name="create_sketch",
            description=(
                "Create ONE sketch feature atomically. Two surfaces in one tool:\n\n"
                "**Coordinate-first** (legacy, for simple sketches): pass entity "
                "dicts without `id` and no `constraints`. The builder hand-computes "
                "positions from your coordinates. Fast for 1–3 primitives where "
                "you already know where everything goes.\n\n"
                "**Constraint-first** (for drawing transcription): give each "
                "entity a user-level `id`, list real-world `constraints` between "
                "them, and let Onshape's solver resolve positions. This is how "
                "the UI works and how engineering drawings are specified.\n\n"
                "Sketch location: pass either `plane` (Front/Top/Right) or "
                "`faceId` (from `list_entities` or the feature_id of a "
                "create_offset_plane). `faceId` wins when both are given.\n\n"
                "### Coordinate-first entity types\n"
                "  rectangle:         {type, corner1:[x,y], corner2:[x,y], variableWidth?, variableHeight?}\n"
                "  rounded_rectangle: {type, corner1:[x,y], corner2:[x,y], cornerRadius}\n"
                "  circle:            {type, center:[x,y], radius, variableRadius?, variableCenter?:[xv,yv]}\n"
                "  line:              {type, start:[x,y], end:[x,y]}\n"
                "  arc:               {type, center:[x,y], radius, startAngle?, endAngle?, variableRadius?, variableCenter?:[xv,yv]}\n\n"
                "### Constraint-first entity types (require `id`)\n"
                "  line:   {type:'line',   id, start:[x,y]?, end:[x,y]?, construction?}\n"
                "  circle: {type:'circle', id, center:[x,y], radius, construction?}\n"
                "  arc:    {type:'arc',    id, center:[x,y], radius, start_angle?, end_angle?, short_arc?, construction?}\n"
                "           — `short_arc` defaults true: if CCW sweep > 180° the "
                "builder silently swaps endpoints so the arc goes the short way "
                "(matches Onshape UI's three-point-arc default). Set false for "
                "the explicit long-way case.\n"
                "  point:  {type:'point',  id, at:[x,y]?, construction?}\n\n"
                "Circle / arc SEEDS (center + radius) are required even when "
                "a DIAMETER or RADIUS constraint will drive the final value — "
                "Onshape's solver needs a starting guess. Line start/end are "
                "optional; seed to [0,0] when omitted and let COINCIDENT / "
                "TANGENT constraints pull endpoints into position.\n\n"
                "### Constraints (constraint-first surface only)\n"
                "Each item: {type, entities?:[id,...] | entity?:id, value?, direction?}.\n"
                "Entity refs are ids, optionally with a sub-point suffix:\n"
                "  `line.start`, `line.end`, `circle.center`, `arc.center`\n"
                "Supported types:\n"
                "  Entity-ref only: HORIZONTAL, VERTICAL (LINES ONLY — not points), "
                "COINCIDENT, TANGENT, CONCENTRIC, PARALLEL, PERPENDICULAR, EQUAL, MIDPOINT\n"
                "  Dimensioned: DIAMETER, RADIUS, DISTANCE (add `direction: HORIZONTAL|VERTICAL|MINIMUM`; "
                "point-to-line: add `side: LEFT|RIGHT` of the line seen start→end, "
                "or the point may flip when the model moves), "
                "ANGLE (value in degrees by default — string \"90 deg\" / \"1.57 rad\" for explicit units)\n"
                "  Binary pair: OFFSET (offset entity + master — pair it with a DISTANCE "
                "constraint on the same two for the offset length)\n"
                "Aliases: HORIZONTAL_DISTANCE → DISTANCE(direction=HORIZONTAL), "
                "VERTICAL_DISTANCE → DISTANCE(direction=VERTICAL), "
                "LENGTH → DISTANCE(direction=MINIMUM) (for line-length or "
                "slot end-to-end dimensions).\n"
                "POINT_ON is NOT a separate type — use COINCIDENT with a point sub-ref.\n\n"
                "### Linking to the origin and to other sketches\n"
                "One ref of a pair constraint may point outside this sketch:\n"
                "  `ext:origin` — the Part Studio origin\n"
                "  `ext:<sketchFeatureId>/<entityId>` — a line, circle, arc or "
                "point of an EARLIER sketch, optionally with .start/.end/.center\n"
                "Example: {type:'COINCIDENT', entities:['hub.center', 'ext:origin']}. "
                "The link is live: when the other sketch moves, this one follows. "
                "Works with COINCIDENT, CONCENTRIC, TANGENT, PARALLEL, "
                "PERPENDICULAR, EQUAL, MIDPOINT and DISTANCE; not ANGLE or "
                "OFFSET. A HORIZONTAL/VERTICAL DISTANCE between points is "
                "signed: list the point with the smaller coordinate first. "
                "A sketch with no `ext:` ref is not anchored; a point at "
                "[0,0] is a free point.\n\n"
                "### Plates and gussets: use `plate`\n"
                "Generates the holes, the outline (arcs around the corner holes "
                "and tangent lines) and the lightening pockets, fully constrained:\n"
                "  {diameter:'#hole', margin:'#margin',\n"
                "   holes:[{id, at:[x,y], x:[pointRef,'#d'], y:[pointRef,'-#d'], diameter?}],\n"
                "   outline:[corner hole ids, counterclockwise, convex],\n"
                "   pockets:[{id, corners:[[x,y],...], edges:[{ref, offset?, side?}], radius}]}\n"
                "`x: [ref, '#d']` puts the hole at ref + d, `'-#d'` at ref - d; write "
                "-(a+b), not -a+b. Pocket corners are the SHARP corners, "
                "counterclockwise; edge i goes from corner i to i+1, on line `ref`, "
                "or at `offset` on its `side` (LEFT|RIGHT seen start→end). `at` and "
                "`corners` are seeds. New ids: `arc_<hole>`, `edge_<holeA>_<holeB>`, "
                "`<pocket>_edge<i>`, `<pocket>_arc<i>`. `entities` and `constraints` "
                "in the same call add anything else, such as a rib axis for `ref`.\n\n"
                "### Rectangular tubes: use `tube`\n"
                "  {at:[left,bottom,right,top], wall:'#wall', left, right, bottom, top, id?}\n"
                "Each side is a pointRef that lies on it, or [pointRef,'#d'] / "
                "[pointRef,'-#d'] for an offset. `at` is the seed. New ids: "
                "`tube_outer_left`, `tube_inner_top`, and so on. An extrude of this "
                "sketch gives the hollow tube.\n\n"
                "Bare numbers are mm; pass strings like \"10 mm\" / \"0.5 in\" "
                "for explicit units."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Sketch name", "default": "Sketch"},
                    "plate": {"type": "object", "description": "Holes, outline and pockets of a plate. See the tool description."},
                    "tube": {"type": "object", "description": "Section of a rectangular tube. See the tool description."},
                    "plane": {
                        "type": "string",
                        "enum": ["Front", "Top", "Right"],
                        "description": "Standard datum plane. Defaults to Front if neither plane nor faceId is given.",
                    },
                    "faceId": {
                        "type": "string",
                        "description": "Deterministic ID of an existing face (from `list_entities`). Mutually exclusive with `plane`; wins if both given.",
                    },
                    "entities": {
                        "type": "array",
                        "minItems": 1,
                        "description": "Mixed list of sketch primitives. Presence of `id` on an entity switches to the constraint-first surface (single-entity circles / arcs / lines + solver-driven positions). See tool description for per-type fields.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {
                                    "type": "string",
                                    "enum": [
                                        "rectangle",
                                        "rounded_rectangle",
                                        "circle",
                                        "line",
                                        "arc",
                                        "point",
                                    ],
                                },
                                "id": {"type": "string"},
                            },
                            "required": ["type"],
                        },
                    },
                    "constraints": {
                        "type": "array",
                        "description": "Constraint-first sketch solver directives. Each item: {type, entities?:[id,...] | entity?:id, value?, direction?}. See tool description for supported types + entity-ref syntax.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "type": {"type": "string"},
                                "entities": {
                                    "type": "array",
                                    "items": {"type": "string"},
                                },
                                "entity": {"type": "string"},
                                "value": {"type": ["string", "number"]},
                                "direction": {
                                    "type": "string",
                                    "enum": ["MINIMUM", "HORIZONTAL", "VERTICAL"],
                                },
                                "side": {"type": "string", "enum": ["LEFT", "RIGHT"]},
                            },
                            "required": ["type"],
                        },
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="edit_sketch",
            description=(
                "Iterate on an existing sketch without rebuilding it. Pass any "
                "of `addEntities`, `addConstraints`, `removeIds` and the server "
                "fetches the current BTMSketch-151, splices the lists, and "
                "re-POSTs. Use this for the second/third pass on a sketch "
                "(adding a hole pattern after the outline lands; tightening a "
                "constraint after a regen check) instead of delete+recreate.\n\n"
                "Every added entity must carry an `id` that is not in use. To "
                "retarget an id, removeIds it first and then addEntities it back.\n\n"
                "To change a dimension or a constraint, do NOT remove the "
                "entity: that gives the geometry a new identity and can empty "
                "Assembly instances. Get the position with inspect_sketch, pass "
                "`removeIds: [\"#12\"]` and the new constraint in addConstraints, "
                "in one call. Positions shift after every edit, so read them again.\n\n"
                "removeIds is a single bag matched against entity ids AND "
                "constraint ids. Cascade: any constraint whose `entities`/"
                "`entity` (or sub-point ref like `line1.start`) names an "
                "entity in removeIds is auto-dropped and reported back in "
                "`cascaded_removals` so you see exactly what got pulled."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "sketchFeatureId": {
                        "type": "string",
                        "description": "featureId of the sketch to edit (from a prior create_sketch).",
                    },
                    "addEntities": {
                        "type": "array",
                        "default": [],
                        "description": (
                            "Entity dicts to append. Each must carry a unique "
                            "`id` plus the type-specific fields the constraint-"
                            "first sketch surface accepts."
                        ),
                        "items": {"type": "object"},
                    },
                    "addConstraints": {
                        "type": "array",
                        "default": [],
                        "description": (
                            "Constraint dicts to append; `id` is optional. Reference entities by user-supplied "
                            "`id` (e.g. `\"entities\": [\"line1\", \"circle1\"]`) "
                            "or sub-points (`\"line1.start\"`). `ext:` refs to the "
                            "origin or earlier sketches work as in create_sketch."
                        ),
                        "items": {"type": "object"},
                    },
                    "removeIds": {
                        "type": "array",
                        "default": [],
                        "items": {"type": "string"},
                        "description": (
                            "User ids to drop. Matches entities AND constraints; "
                            "`#<n>` drops the constraint at position n. "
                            "Constraints referencing a removed entity cascade "
                            "out and are reported in cascaded_removals."
                        ),
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "sketchFeatureId"],
            },
        ),
        Tool(
            name="inspect_sketch",
            description=(
                "Return a compact text view of a BTMSketch-151's entities (with "
                "the coordinates of the solved model) and constraints (with "
                "their position, `#n`). Use before calling `edit_sketch` "
                "to learn the entity ids + sub-points (`<id>.start` / `.end` "
                "/ `.center`) that constraint refs target. Cheaper and easier "
                "to scan than `get_features`.\n\n"
                "Locate the sketch by `sketchFeatureId` (preferred), by "
                "`sketchName`, or — if the element has exactly one sketch — "
                "omit both."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "sketchFeatureId": {
                        "type": "string",
                        "description": "featureId of the target BTMSketch-151 (preferred).",
                    },
                    "sketchName": {
                        "type": "string",
                        "description": "Sketch name as shown in the feature tree. Used when sketchFeatureId is not given.",
                    },
                    "includeRaw": {
                        "type": "boolean",
                        "description": "When true, also include the raw BTMSketch-151 JSON under `raw`.",
                        "default": False,
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="render_sketch",
            description=(
                "Render a BTMSketch-151 to a 2D PNG (sketch-local mm, looking "
                "down the sketch normal). Onshape's /shadedviews shows solids "
                "but not sketch geometry — this plots each line / arc / "
                "circle / point directly and overlays constraint badges: "
                "FIX = red square, LENGTH / DIAMETER / RADIUS / DISTANCE = "
                "green label, HORIZONTAL / VERTICAL = H/V tag.\n\n"
                "Complements `inspect_sketch` (structured text). Same entity "
                "ids are labeled on the drawing. Returns an image_id that "
                "`crop_image` can zoom into."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "sketchFeatureId": {
                        "type": "string",
                        "description": "featureId of the target BTMSketch-151 (preferred).",
                    },
                    "sketchName": {
                        "type": "string",
                        "description": "Sketch name. Used when sketchFeatureId is not given.",
                    },
                    "width": {"type": "integer", "default": 1000},
                    "height": {"type": "integer", "default": 800},
                    "showLabels": {
                        "type": "boolean",
                        "default": True,
                        "description": "Label each entity with its id on the drawing.",
                    },
                    "showConstraints": {
                        "type": "boolean",
                        "default": True,
                        "description": "Overlay FIX / dimension / H / V badges.",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="list_sketches",
            description=(
                "List every sketch in a Part Studio with featureId, name, "
                "status, and entity / constraint counts. Use to pick the "
                "right sketch before drilling in with `inspect_sketch`."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        # === Feature Tools ===
        Tool(
            name="create_fillet",
            description="Create a fillet (rounded edge) on one or more edges",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Fillet name", "default": "Fillet"},
                    "radius": {
                        "type": ["number", "string"],
                        "description": "Fillet radius. Bare numbers are mm (CAD default); use \"2 mm\" / \"0.125 in\" for explicit units.",
                    },
                    "edgeIds": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Deterministic IDs of edges to fillet",
                    },
                    "variableRadius": {"type": "string", "description": "Optional variable name for radius"},
                },
                "required": ["documentId", "workspaceId", "elementId", "radius", "edgeIds"],
            },
        ),
        Tool(
            name="create_chamfer",
            description="Create a chamfer (beveled edge) on one or more edges",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Chamfer name", "default": "Chamfer"},
                    "distance": {
                        "type": ["number", "string"],
                        "description": "Chamfer distance. Bare numbers are mm; use \"2 mm\" / \"0.125 in\" for explicit units.",
                    },
                    "edgeIds": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Deterministic IDs of edges to chamfer",
                    },
                    "variableDistance": {"type": "string", "description": "Optional variable name for distance"},
                },
                "required": ["documentId", "workspaceId", "elementId", "distance", "edgeIds"],
            },
        ),
        Tool(
            name="create_shell",
            description=(
                "Hollow out a solid body into a thin-walled shell. Pass the face IDs "
                "(from `list_entities`) you want REMOVED; the remaining faces become the "
                "shell wall. Inward by default — the outer bounding box is preserved and "
                "material is eaten inside. Returns the standard {ok, status, feature_id, "
                "changes?} contract."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Shell name", "default": "Shell"},
                    "thickness": {
                        "type": ["number", "string"],
                        "description": "Wall thickness. Bare numbers are mm; use \"1.5 mm\" / \"0.0625 in\" for explicit units.",
                    },
                    "faceIds": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "description": "Deterministic IDs of faces to REMOVE. Everything else keeps the shell wall.",
                    },
                    "outward": {
                        "type": "boolean",
                        "default": False,
                        "description": "If true, offset the shell OUTSIDE the original surface (grows bbox). Default false (inward, preserves bbox) — the common enclosure case.",
                    },
                    "variableThickness": {"type": "string", "description": "Optional variable name for thickness"},
                },
                "required": ["documentId", "workspaceId", "elementId", "thickness", "faceIds"],
            },
        ),
        Tool(
            name="create_offset_plane",
            description=(
                "Create an offset construction plane: a datum plane parallel to a "
                "reference plane or face, shifted by a signed distance. Use when you "
                "need to sketch at a specific Z (e.g. 2.5 mm above the Top plane) "
                "without an existing face there. Pass a `plane` (Front/Top/Right) to "
                "offset from a standard datum, OR a `referenceFaceId` (from "
                "`list_entities`) to offset from a face. The new plane becomes a "
                "sketch target — pass its `feature_id` as the `faceId` arg to any "
                "sketch primitive."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Plane name", "default": "Offset Plane"},
                    "offset": {
                        "type": ["number", "string"],
                        "description": "Signed offset. Bare numbers are mm; use \"2.5 mm\" / \"0.1 in\" for explicit units, or an expression such as \"#frame/2-#pitch*2\". Positive follows the reference outward normal; negate or set `flip` to invert.",
                    },
                    "plane": {
                        "type": "string",
                        "enum": ["Front", "Top", "Right"],
                        "description": "Standard datum plane to offset from. Mutually exclusive with `referenceFaceId`.",
                    },
                    "referenceFaceId": {
                        "type": "string",
                        "description": "Deterministic face ID to offset from (from `list_entities`). Mutually exclusive with `plane`.",
                    },
                    "flip": {
                        "type": "boolean",
                        "default": False,
                        "description": "Invert the offset direction.",
                    },
                    "variableOffset": {"type": "string", "description": "Optional variable name for offset"},
                },
                "required": ["documentId", "workspaceId", "elementId", "offset"],
            },
        ),
        Tool(
            name="create_revolve",
            description="Create a revolve feature by rotating a sketch around an axis",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Revolve name", "default": "Revolve"},
                    "sketchFeatureId": {"type": "string", "description": "ID of sketch to revolve"},
                    "axis": {
                        "type": "string",
                        "enum": ["X", "Y", "Z"],
                        "description": "Axis of revolution",
                        "default": "Y",
                    },
                    "angle": {"type": "number", "description": "Revolve angle in degrees", "default": 360},
                    "operationType": {
                        "type": "string",
                        "enum": ["NEW", "ADD", "REMOVE", "INTERSECT"],
                        "description": "Revolve operation type",
                        "default": "NEW",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "sketchFeatureId"],
            },
        ),
        Tool(
            name="create_linear_pattern",
            description=(
                "Create a linear pattern of features. Requires a deterministic edge id "
                "whose direction the pattern will follow — Onshape has no implicit "
                "world-X axis usable here. Workflow: create a reference (a sketch line "
                "on any plane pointing the direction you want, or pick an existing body "
                "edge via list_entities), then pass its id as directionEdgeId."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Pattern name", "default": "Linear pattern"},
                    "featureIds": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Feature IDs to pattern",
                    },
                    "distance": {
                        "type": ["number", "string"],
                        "description": "Distance between pattern instances. Bare numbers are mm; use \"10 mm\" / \"0.5 in\" for explicit units.",
                    },
                    "count": {"type": ["integer", "string"], "description": "Total number of instances, or an expression such as \"round(#length/#pitch)\"", "default": 2},
                    "directionEdgeId": {
                        "type": "string",
                        "description": (
                            "Deterministic id of an edge whose direction the pattern "
                            "follows. Get from list_entities(kinds=['edges']) on an "
                            "existing body, or from a sketch line you drew specifically "
                            "as a reference. `ext:<sketchFeatureId>/<lineId>` uses a "
                            "sketch line without looking up an id. Required."
                        ),
                    },
                },
                "required": [
                    "documentId", "workspaceId", "elementId",
                    "featureIds", "distance", "directionEdgeId",
                ],
            },
        ),
        Tool(
            name="create_circular_pattern",
            description="Create a circular pattern of features around an edge or a cylindrical face",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Pattern name", "default": "Circular pattern"},
                    "featureIds": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Feature IDs to pattern",
                    },
                    "count": {"type": "integer", "description": "Total number of instances"},
                    "angle": {"type": "number", "description": "Total angle spread in degrees", "default": 360},
                    "axisEntityId": {
                        "type": "string",
                        "description": "Deterministic id of the axis: a line edge, a circular edge or a cylindrical face (from list_entities), or `ext:<sketchFeatureId>/<lineId>`",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "featureIds", "count", "axisEntityId"],
            },
        ),
        Tool(
            name="create_boolean",
            description="Perform a boolean operation (union, subtract, intersect) on bodies",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "name": {"type": "string", "description": "Boolean name", "default": "Boolean"},
                    "booleanType": {
                        "type": "string",
                        "enum": ["UNION", "SUBTRACT", "INTERSECT"],
                        "description": "Boolean operation type",
                    },
                    "toolBodyIds": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Deterministic IDs of tool bodies",
                    },
                    "targetBodyIds": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Deterministic IDs of target bodies (for SUBTRACT/INTERSECT)",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "booleanType", "toolBodyIds"],
            },
        ),
        # === FeatureScript Tools ===
        Tool(
            name="eval_featurescript",
            description="Evaluate a FeatureScript expression in a Part Studio (read-only, for querying geometry)",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "script": {"type": "string", "description": "FeatureScript lambda expression to evaluate"},
                },
                "required": ["documentId", "workspaceId", "elementId", "script"],
            },
        ),
        Tool(
            name="get_bounding_box",
            description="Get the tight bounding box of all parts in a Part Studio",
            inputSchema={
                "type": "object",
                "properties": {
                    "versionId": {
                        "type": "string",
                        "description": "Read this version (/v/) instead of a workspace; workspaceId is then not needed",
                    },
                    "microversionId": {
                        "type": "string",
                        "description": "Read this microversion (/m/) instead of a workspace; exclusive with versionId",
                    },
                    "linkDocumentId": {
                        "type": "string",
                        "description": "With versionId: id of the (e.g. public) document that links to this one, granting read access through it",
                    },
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["documentId", "elementId"],
            },
        ),
        # === Export Tools ===
        Tool(
            name="export_part_studio",
            description=(
                "Export a Part Studio to STL, STEP, PARASOLID, GLTF, or OBJ. "
                "Blocks until Onshape finishes the translation, downloads the "
                "bytes, and writes them to /tmp/onshape-mcp-exports/. Returns "
                "the on-disk path, size, and final state so the user can open "
                "the file. Raises an explicit error on FAILED or timeout."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "format": {
                        "type": "string",
                        "enum": ["STL", "STEP", "PARASOLID", "GLTF", "OBJ"],
                        "description": "Export format",
                        "default": "STL",
                    },
                    "partId": {"type": "string", "description": "Optional specific part ID to export"},
                    "timeoutSeconds": {
                        "type": "number",
                        "description": "Max seconds to wait for translation",
                        "default": 120,
                    },
                    "pollIntervalSeconds": {
                        "type": "number",
                        "description": "Seconds between status polls",
                        "default": 1.0,
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="export_assembly",
            description=(
                "Export an Assembly to STL, STEP, or GLTF. Blocks until "
                "Onshape finishes the translation, downloads the bytes, and "
                "writes them to /tmp/onshape-mcp-exports/. Returns on-disk "
                "path, size, and final state."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "format": {
                        "type": "string",
                        "enum": ["STL", "STEP", "GLTF"],
                        "description": "Export format",
                        "default": "STL",
                    },
                    "timeoutSeconds": {
                        "type": "number",
                        "description": "Max seconds to wait for translation",
                        "default": 120,
                    },
                    "pollIntervalSeconds": {
                        "type": "number",
                        "description": "Seconds between status polls",
                        "default": 1.0,
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="check_assembly_interference",
            description=(
                "Find solids that overlap in an assembly, at any depth, from the real shape of the "
                "parts: a part inside a tube without touching it is clear. Also returns the size of "
                "the assembly. For a mechanism that moves, use check_motion. Costs 1 call, and 1 for each "
                "different Part Studio, version or configuration: pass `instanceIds` to read only what changed and what is near it."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "instanceIds": {"type": "array", "items": {"type": "string"}, "minItems": 2,
                                    "description": "Compare only these instances with each other. Default: all"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="get_assembly_positions",
            description="Get positions, sizes, and world-space bounds of all instances in an assembly (in mm).",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="set_instance_position",
            description="Set an instance to an ABSOLUTE position (bare numbers = mm; strings like \"20 mm\" / \"0.5 in\" for explicit units). Unlike transform_instance this sets absolute coords and resets rotation to identity. Note: fails on fixed/grounded instances (API returns 400).",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "instanceId": {"type": "string", "description": "Instance ID to position"},
                    "x": {"type": ["number", "string"], "description": "Absolute X position. Bare = mm; unit-strings like \"20 mm\" / \"0.5 in\" respected."},
                    "y": {"type": ["number", "string"], "description": "Absolute Y position. Bare = mm; unit-strings respected."},
                    "z": {"type": ["number", "string"], "description": "Absolute Z position. Bare = mm; unit-strings respected."},
                },
                "required": ["documentId", "workspaceId", "elementId", "instanceId", "x", "y", "z"],
            },
        ),
        Tool(
            name="align_instance_to_face",
            description="Position source instance flush against a face of target instance. Faces: front (min Y), back (max Y), left (min X), right (max X), bottom (min Z), top (max Z). Only moves the perpendicular axis; other axes stay unchanged.",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "sourceInstanceId": {"type": "string", "description": "Instance ID to move"},
                    "targetInstanceId": {"type": "string", "description": "Instance ID to align against"},
                    "face": {
                        "type": "string",
                        "enum": ["front", "back", "left", "right", "top", "bottom"],
                        "description": "Face of target to align source against",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId", "sourceInstanceId", "targetInstanceId", "face"],
            },
        ),
        Tool(
            name="get_body_details",
            description="Get face-level geometry details for all parts in a Part Studio. Returns face deterministic IDs, surface types (PLANE, CYLINDER, etc.), and for planar faces: normal vectors and origin points. Use face IDs with mate connector tools.",
            inputSchema={
                "type": "object",
                "properties": {
                    "versionId": {
                        "type": "string",
                        "description": "Read this version (/v/) instead of a workspace; workspaceId is then not needed",
                    },
                    "microversionId": {
                        "type": "string",
                        "description": "Read this microversion (/m/) instead of a workspace; exclusive with versionId",
                    },
                    "linkDocumentId": {
                        "type": "string",
                        "description": "With versionId: id of the (e.g. public) document that links to this one, granting read access through it",
                    },
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["documentId", "elementId"],
            },
        ),
        Tool(
            name="get_assembly_features",
            description="Get all features (mates, mate connectors, etc.) from an assembly with their current state (OK, ERROR, SUPPRESSED). Useful for inspecting existing mates and debugging assembly issues.",
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="get_face_coordinate_system",
            description=(
                "Query the true outward-facing coordinate system for a face on an assembly instance. "
                "Returns the guaranteed outward normal (Z-axis), tangent axes (X/Y), and origin. "
                "More reliable than body details normals. Use this to verify face orientations before creating mates."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "instanceId": {"type": "string", "description": "Instance ID containing the face"},
                    "faceId": {"type": "string", "description": "Face deterministic ID (from body details)"},
                },
                "required": ["documentId", "workspaceId", "elementId", "instanceId", "faceId"],
            },
        ),
        # === Visual / Rendering Tools (added by dyna-fork) ===
        Tool(
            name="render_part_studio_views",
            description=(
                "Render one or more shaded views of a Part Studio and return the PNGs so "
                "Claude can actually see the 3D result. Use this after every feature that "
                "creates or modifies visible geometry. The returned image_ids can be passed "
                "to crop_image to zoom into suspicious regions. Claude Opus 4.7 spatial "
                "reasoning is weak — always render the view you need rather than mentally "
                "rotating. Default views: iso, top, front, right."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "views": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": (
                            "List of named views (iso, top, front, back, left, right, bottom) "
                            "or raw comma-separated 12-float viewMatrix strings."
                        ),
                        "default": ["iso", "top", "front", "right"],
                    },
                    "width": {"type": "integer", "default": 1200, "description": "Output width in pixels"},
                    "height": {"type": "integer", "default": 800, "description": "Output height in pixels"},
                    "edges": {"type": "boolean", "default": True, "description": "Render feature/silhouette edges"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="render_assembly_views",
            description=(
                "Render shaded views of an Assembly. Same semantics as render_part_studio_views."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Assembly element ID"},
                    "views": {
                        "type": "array",
                        "items": {"type": "string"},
                        "default": ["iso", "top", "front", "right"],
                    },
                    "width": {"type": "integer", "default": 1200},
                    "height": {"type": "integer", "default": 800},
                    "edges": {"type": "boolean", "default": True},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="extract_drawing_dimensions",
            description=(
                "OCR a drawing PNG and return every numeric callout it can read, "
                "grouped by kind: length / radius / diameter / thread / angle / "
                "count / scale. Each callout includes pixel-position so you can map "
                "it to a specific feature in the drawing (compare against your view "
                "of the image). USE THIS BEFORE READING DIMS BY EYE — Tesseract is "
                "more reliable than your vision pass on small text. Known limit: "
                "Ø often misreads as '9' (e.g. 'Ø50' → '950'); cross-check "
                "high-significance dims with crop_image at native resolution."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "imagePath": {
                        "type": "string",
                        "description": "Filesystem path to a drawing PNG.",
                    },
                },
                "required": ["imagePath"],
            },
        ),
        Tool(
            name="load_local_image",
            description=(
                "Read a PNG from disk (e.g. the brief's reference drawing) into "
                "the image cache so you can crop_image into it at native resolution. "
                "Returns image_id + dimensions. Without this, the reference image "
                "lives only in the prompt as inline base64 — no way to zoom into a "
                "dimension callout. Use this ONCE per brief on the reference path "
                "you were given, then crop_image to read small text."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "imagePath": {
                        "type": "string",
                        "description": "Filesystem path to a PNG readable by the MCP server.",
                    },
                },
                "required": ["imagePath"],
            },
        ),
        Tool(
            name="compare_to_reference",
            description=(
                "Render your current Part Studio at iso/top/front/right and COMPOSITE the "
                "result directly under a reference image from disk. Returns a single side-"
                "by-side PNG: reference on top, your build's 4 views on the bottom row, "
                "both at the same horizontal extent so silhouettes line up visually. Use "
                "this whenever you want to cross-check feature count / placement / "
                "proportion against the brief's reference figure — it removes the need to "
                "squint back and forth across separate images. The reference path you pass "
                "is a filesystem path readable by the MCP server (typically the brief's "
                "iso or drawing PNG)."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string"},
                    "referenceImagePath": {
                        "type": "string",
                        "description": "Absolute or cwd-relative filesystem path to the reference PNG.",
                    },
                    "views": {
                        "type": "array",
                        "items": {"type": "string"},
                        "description": "Views to render for the agent row. Default: iso,top,front,right.",
                    },
                    "width": {"type": "integer", "default": 800},
                    "height": {"type": "integer", "default": 600},
                },
                "required": ["documentId", "workspaceId", "elementId", "referenceImagePath"],
            },
        ),
        Tool(
            name="crop_image",
            description=(
                "Zoom into a region of a cached image by normalized 0..1 bounding box. "
                "Use after render_* when you need to inspect a detail — a specific face, "
                "a feature edge, a suspicious fillet. (0,0) is top-left, (1,1) is "
                "bottom-right. Returns a new image keyed by its own image_id. This is "
                "the pattern behind Anthropic's CharXiv 84.7 -> 91.0% 'with tools' "
                "benchmark result; use it liberally."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "imageId": {"type": "string", "description": "image_id from a previous render_* or crop_image call"},
                    "x1": {"type": "number", "minimum": 0, "maximum": 1, "description": "Left edge (0..1)"},
                    "y1": {"type": "number", "minimum": 0, "maximum": 1, "description": "Top edge (0..1)"},
                    "x2": {"type": "number", "minimum": 0, "maximum": 1, "description": "Right edge (0..1), must be > x1"},
                    "y2": {"type": "number", "minimum": 0, "maximum": 1, "description": "Bottom edge (0..1), must be > y1"},
                },
                "required": ["imageId", "x1", "y1", "x2", "y2"],
            },
        ),
        Tool(
            name="list_entities",
            description=(
                "Enumerate every face, edge, and vertex of every body in a Part Studio "
                "with deterministic IDs you can drop into subsequent feature payloads. "
                "Each entity has a human-readable 'description' like 'plane / outward +Z / "
                "origin (0.0,0.0,15.0) mm' or 'cylinder / radius 5.00 mm / origin ... mm' "
                "so you can pick the right one by reading rather than geometric reasoning. "
                "Call this after ANY feature that creates or modifies bodies, before "
                "sketching on a face, filleting an edge, mating to a face, or otherwise "
                "referencing picked geometry. IDs (JHK, JNC, JHl, ...) are the "
                "'deterministicIds' you put in a BTMIndividualQuery-138 query entry.\n\n"
                "FILTERS (all optional; prune BEFORE serialization so responses stay small "
                "on complex parts): `geometry_type` (PLANE/CYLINDER/LINE/ARC/...), "
                "`outward_axis` (+X/-X/+Y/-Y/+Z/-Z), `at_z_mm` + `at_z_tol_mm` (faces "
                "pick by origin Z; edges pick by midpoint Z), `radius_range_mm` "
                "([min,max] mm; cylinders/arcs/circles), `length_range_mm` ([min,max] mm; "
                "edges only). The response echoes `filters` and reports both "
                "`original_counts` and `filtered_counts` per body so you can see how much "
                "pruning happened."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string", "description": "Document ID"},
                    "workspaceId": {"type": "string", "description": "Workspace ID"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "kinds": {
                        "type": "array",
                        "items": {"type": "string", "enum": ["faces", "edges", "vertices"]},
                        "description": "Subset to return; defaults to all three.",
                        "default": ["faces", "edges", "vertices"],
                    },
                    "bodyIndex": {
                        "type": "integer",
                        "description": "0-based body index to limit output. Omit for all bodies.",
                    },
                    "geometryType": {
                        "type": "string",
                        "description": (
                            "Case-insensitive type filter. For faces: PLANE, CYLINDER, "
                            "CONE, TORUS, SPHERE, B_SURFACE. For edges: LINE, CIRCLE, "
                            "ARC, B_CURVE. Entities without the named type are pruned."
                        ),
                    },
                    "outwardAxis": {
                        "type": "string",
                        "enum": ["+X", "-X", "+Y", "-Y", "+Z", "-Z"],
                        "description": (
                            "Face filter: keep only faces whose body-outward normal is "
                            "this world axis. Falls back to `normal_axis` for faces the "
                            "FS probe couldn't evaluate."
                        ),
                    },
                    "atZmm": {
                        "type": "number",
                        "description": (
                            "Z cut in mm. Keep only faces whose origin Z (planar) is "
                            "within `atZtolMm` of this value, and edges whose midpoint "
                            "Z is within tolerance."
                        ),
                    },
                    "atZtolMm": {
                        "type": "number",
                        "description": "Tolerance around atZmm in mm; default 0.5.",
                        "default": 0.5,
                    },
                    "radiusRangeMm": {
                        "type": "array",
                        "items": {"type": "number"},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": (
                            "[min_mm, max_mm] inclusive. Keeps only entities with a "
                            "radius in range (cylinders/cones/tori for faces; "
                            "circles/arcs for edges)."
                        ),
                    },
                    "lengthRangeMm": {
                        "type": "array",
                        "items": {"type": "number"},
                        "minItems": 2,
                        "maxItems": 2,
                        "description": "Edges only: [min_mm, max_mm] inclusive edge length.",
                    },
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="describe_part_studio",
            description=(
                "One-shot snapshot of a Part Studio's entire design state. Returns BOTH a "
                "structured text representation (feature tree with statuses, face and edge "
                "counts per body, bounding box, mass properties; `includeFaces` adds every "
                "face with its deterministic ID and position) AND the multi-view rendered "
                "images (iso/top/front/right by default). Use this INSTEAD OF chaining "
                "get_features + list_entities + render_part_studio_views + get_mass_properties "
                "after every mutation. The text is what you reason over (reliable for you). "
                "The images catch visual regressions the text misses. Image_ids returned "
                "in the text can be cropped via crop_image."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "versionId": {
                        "type": "string",
                        "description": "Read this version (/v/) instead of a workspace; workspaceId is then not needed",
                    },
                    "microversionId": {
                        "type": "string",
                        "description": "Read this microversion (/m/) instead of a workspace; exclusive with versionId",
                    },
                    "linkDocumentId": {
                        "type": "string",
                        "description": "With versionId: id of the (e.g. public) document that links to this one, granting read access through it",
                    },
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "views": {
                        "type": "array",
                        "items": {"type": "string"},
                        "default": ["iso", "top", "front", "right"],
                        "description": "Named views to render (iso/top/front/back/left/right/bottom).",
                    },
                    "renderWidth": {"type": "integer", "default": 1200},
                    "renderHeight": {"type": "integer", "default": 800},
                    "includeFaces": {
                        "type": "boolean",
                        "default": False,
                        "description": "List every face with its ID. Long on real parts; list_entities filters.",
                    },
                },
                "required": ["documentId", "elementId"],
            },
        ),
        Tool(
            name="measure",
            description=(
                "Numeric distance + angle between two entities (faces/edges/vertices) "
                "picked by deterministic ID. Use this instead of eyeballing a render when "
                "you need precise geometric facts: 'are these faces parallel?', 'what's "
                "the distance between the top face and the hole floor?', 'is this edge "
                "perpendicular to that plane?'. Input: two IDs from list_entities. Returns "
                "point_distance_m, angle_deg, parallel/perpendicular flags, and when "
                "applicable a projected plane-to-plane or point-to-plane distance. Always "
                "prefer this over visual inspection for precision-sensitive decisions."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "entityAId": {"type": "string", "description": "Deterministic ID of entity A"},
                    "entityBId": {"type": "string", "description": "Deterministic ID of entity B"},
                },
                "required": ["documentId", "workspaceId", "elementId", "entityAId", "entityBId"],
            },
        ),
        Tool(
            name="get_mass_properties",
            description=(
                "Mass properties (volume, mass, center of mass, principal inertia, bbox) "
                "for every body in a Part Studio, or a specific part if partId is given. "
                "Values come as [min, mean, max] uncertainty triples. Mass is zero unless "
                "a material is assigned; volume and centroid are always meaningful."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "versionId": {
                        "type": "string",
                        "description": "Read this version (/v/) instead of a workspace; workspaceId is then not needed",
                    },
                    "microversionId": {
                        "type": "string",
                        "description": "Read this microversion (/m/) instead of a workspace; exclusive with versionId",
                    },
                    "linkDocumentId": {
                        "type": "string",
                        "description": "With versionId: id of the (e.g. public) document that links to this one, granting read access through it",
                    },
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "partId": {
                        "type": "string",
                        "description": "Optional specific part ID. Omit for all parts.",
                    },
                },
                "required": ["documentId", "elementId"],
            },
        ),
        Tool(
            name="list_cached_images",
            description=(
                "List every image currently in the in-process render cache with its "
                "metadata (view, source part studio, dimensions, crop lineage). Use to "
                "recover an image_id you need to crop or re-render, or to audit what "
                "you've looked at so far."
            ),
            inputSchema={"type": "object", "properties": {}},
        ),
        Tool(
            name="generate_plate",
            description=(
                "Design a flat plate, gusset or bracket with lightening pockets. You choose the "
                "holes and the ribs; it does the geometry. WITHOUT documentId it sends NOTHING to "
                "Onshape: it returns a drawing, weight and warnings, for the plan the user approves. "
                "Iterate there, it is free. WITH documentId, workspaceId and elementId (only after "
                "approval) it creates 4 native, editable features on the Top plane in 6 calls: a "
                "sketch with holes and outline, its extrude, a sketch with the pockets, its cut. The "
                "pockets are dimensioned from the holes, ribs and edges, so they follow when the user "
                "moves a hole or changes a dimension. Suppress the cut to remove the pockets.\n\n"
                "Bare numbers are mm; \"0.25 in\" also works. Hole ids are the group id plus a number "
                "from 1: group A has A1, A2... `ribs` are paths through hole ids or [x,y] points, such "
                "as [\"A1\",\"B1\",\"A2\"]; run a rib to the outline to split a pocket there. No "
                "ribs, no pockets. It does not check strength, does not cut countersinks (it only "
                "reserves the room) and does not set the material."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "thickness": {"type": ["number", "string"]},
                    "holes": {
                        "type": "array", "minItems": 1,
                        "description": "Groups of equal holes. The first hole of a group is placed from the origin, the others from it.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string", "description": "Letters only, such as A"},
                                "diameter": {"type": ["number", "string"]},
                                "at": {"type": "array", "minItems": 1, "description": "[[x, y], ...]", "items": {"type": "array"}},
                                "wall": {"type": ["number", "string"], "description": "Material around these holes, if not the plate's `wall`"},
                                "countersink": {"type": "object", "description": "{diameter, angle: 82}"},
                            },
                            "required": ["id", "diameter", "at"],
                        },
                    },
                    "outline": {
                        "type": "array", "items": {"type": "array"},
                        "description": "Vertices [x, y, sagitta?], counterclockwise. Sagitta is the height of the arc to the next vertex, positive outwards. Omit it to wrap the holes.",
                    },
                    "ribs": {"type": "array", "items": {"type": "array"}},
                    "wall": {"type": ["number", "string"], "description": "Material around each hole. Default 0.25 in; between a screw hole (up to 0.27 in) and a pocket, 0.15 in"},
                    "ribWidth": {"type": ["number", "string"], "description": "Default 0.1875 in on plates under 0.15 in thick, 0.25 in on thicker ones. Offer 0.15 in, the default and 0.5 in in the plan; the user picks"},
                    "border": {"type": ["number", "string"], "description": "Material between pocket and edge. Default: same as ribWidth"},
                    "cornerRadius": {"type": ["number", "string"], "description": "Pocket corners. Default 0.15 in; down to 3/32 in if the cutter is 3/16 in or smaller"},
                    "material": {"type": "string", "enum": ["6061", "7075", "policarbonato"], "description": "For the weight only. Default 6061"},
                    "variables": {
                        "type": "object",
                        "description": "Variables that already exist in the Part Studio, by length: {thickness, wall, ribWidth, border, cornerRadius}. Their values must equal the lengths above.",
                    },
                    "name": {"type": "string", "description": "Name of the plate, used in the features"},
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["name", "thickness", "holes"],
            },
        ),
        Tool(
            name="generate_belts",
            description=(
                "Belts (HTD 5 mm) and chains (#25, #35) as smooth loops around 2 wheels each, without teeth or links, to show the path and "
                "what it would hit. WITHOUT documentId it sends NOTHING: it returns a drawing, the teeth or links of each loop, and a warning "
                "when the centers do not fit it. WITH documentId, workspaceId and elementId (only after approval) it creates native sketches "
                "and extrudes: 1 call for each group of loops with the same heights and width, 1 for each height, 2 for the check. With `assembly` it also "
                "inserts them there, loose, for 3 more: put each one in the group it moves with. Use the centers that plan_transmission returns."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "plane": {"type": "string", "enum": ["Top", "Right"], "description": "Plane of the wheels. Default Top"},
                    "loops": {"type": "array", "minItems": 1, "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string"},
                            "type": {"type": "string", "enum": ["belt", "chain"]},
                            "size": {"type": "string", "enum": ["25", "35"], "description": "Of a chain. Default 25"},
                            "wheels": {"type": "array", "minItems": 2, "maxItems": 2, "items": {
                                "type": "object",
                                "properties": {"at": {"type": "array", "minItems": 2, "maxItems": 2, "items": _LENGTH}, "teeth": {"type": "integer"}},
                                "required": ["at", "teeth"]}},
                            "loop": {"type": "integer", "description": "Teeth of the belt or links. Default: the nearest to the centers"},
                            "width": {**_LENGTH, "description": "Default 9 mm for a belt, and the real one for a chain"},
                            "z": _HEIGHTS,
                        },
                        "required": ["type", "wheels"]}},
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio"},
                    "existingParts": {"type": "integer", "description": "Parts the Part Studio has before this. Needed with `assembly`"},
                    "assembly": {"type": "string", "description": "Assembly element ID to insert the loops in"},
                    "resume": {"type": "object", "description": "`features` of a call that stopped, to go on from there"},
                },
                "required": ["name", "loops"],
            },
        ),
        Tool(
            name="generate_tube",
            description=(
                "Design a drilled rectangular tube, or round spacers (pass `spacers` and no tube size). WITHOUT documentId it sends NOTHING to Onshape: it "
                "returns a drawing, weight and warnings, for the plan the user approves. WITH documentId, "
                "workspaceId and elementId (only after approval) it creates native, editable features: a "
                "sketch of the section and its extrude, then a sketch and a cut for each drilled direction, "
                "in 4 calls plus 2 per direction. The tube runs along X from the origin, width along Y, "
                "height along Z. Each kind of spacer is a sketch and an extrude: 2 calls, plus 2 for the check; "
                "equal ones share them.\n\n"
                "With `converter` it uses the community's Tube Converter instead: a solid bar and one feature, 5 calls "
                "in all, with the holes of both directions on a centered grid, the part name and 6061-T6. Prefer it for a "
                "tube drilled in both directions. Use `holes` for loose holes, gaps or one direction, and neither "
                "for a plain tube.\n\n"
                "Bare numbers are mm; \"0.25 in\" also works. Ask the user for the section, length, wall and holes. There is "
                "no default section or length; if the user says nothing about the wall and holes, pass `converter: {}` for its defaults. Every hole goes through both walls. In a grid, one dimension drives the "
                "pitch, but a longer tube does not gain holes: generate it again. A tube bought drilled comes "
                "from find_cots. No angled cuts, pockets or strength check."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the tube, used in the features"},
                    "width": {"type": ["number", "string"], "description": "Outside, across the top face"},
                    "height": {"type": ["number", "string"], "description": "Outside, across the side face"},
                    "wall": {"type": ["number", "string"], "description": "Required without `converter`, which defaults to 0.125 in"},
                    "length": {"type": ["number", "string"]},
                    "converter": {
                        "type": "object",
                        "description": "Use the Tube Converter. {} keeps its defaults. Not with `holes`",
                        "properties": {
                            "spacing": {"type": ["number", "string"], "description": "Default 0.5 in"},
                            "diameter": {"type": ["number", "string"], "description": "Default 0.196 in"},
                            "wideFace": {"type": "string", "enum": ["HIGHTIDE", "CITRUS", "BOB"],
                                         "description": "Faces over 1.5 in: 2 rows 1.5 in apart (default), 2 rows 1 in apart, or 4 rows 0.5 in apart"},
                            "narrowFace": {"type": "string", "enum": ["ONEROW", "TWOROW"], "description": "Other faces: 1 row (default) or 2 rows 0.5 in apart"},
                        },
                    },
                    "holes": {
                        "type": "array",
                        "description": "Each item is a grid, or loose holes if it has `at`.",
                        "items": {
                            "type": "object",
                            "properties": {
                                "face": {"type": "string", "enum": ["top", "side"], "description": "Default top"},
                                "diameter": {"type": ["number", "string"], "description": "Default 0.196 in"},
                                "pitch": {"type": ["number", "string"], "description": "Default 0.5 in"},
                                "rows": {"type": "array", "description": "Distance of each row from the tube edge. Default: one, centered"},
                                "start": {"type": ["number", "string"], "description": "Tube end to the first hole. Default: the pitch"},
                                "end": {"type": ["number", "string"], "description": "Least from the last hole to the other end. Default: same as start"},
                                "skip": {"type": "array", "description": "[[from, to], ...] along the tube, without holes", "items": {"type": "array"}},
                                "at": {"type": "array", "description": "Loose holes: [[along the tube, from the edge], ...]", "items": {"type": "array"}},
                            },
                        },
                    },
                    "spacers": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "length": {"type": ["number", "string"]},
                                "od": {"type": ["number", "string"], "description": "Default 0.375 in; required with `hex`"},
                                "bore": {"type": ["number", "string"], "description": "Round hole. Default 0.196 in"},
                                "hex": {"type": ["number", "string"], "description": "Shaft across the flats, for a hexagonal hole"},
                                "clearance": {"type": ["number", "string"], "description": "Added to `hex`. 0.005 to 0.010 in for a printed one that slides"},
                                "quantity": {"type": "integer", "description": "Default 1"},
                            },
                            "required": ["length"],
                        },
                    },
                    "material": {"type": "string", "enum": ["6061", "7075", "policarbonato"], "description": "For the weight only. Tube default 6061; spacers have no default"},
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["name"],
            },
        ),
        Tool(
            name="generate_chassis_plate",
            description=(
                "Design the bottom plate of a square swerve chassis with SDS MK4i modules: outline with the corner cuts, rows of "
                "holes on the 4 frame tubes, rows on cross tubes, and the holes of the middle. WITHOUT documentId it sends NOTHING to "
                "Onshape: it returns a drawing, weight, warnings and `calls`, for the plan the user approves. WITH documentId, "
                "workspaceId and elementId (only after approval) it creates native, editable features in 10 calls, plus 3 for each "
                "direction with cross tubes. If it stops midway, call it again with the same input and `resume`.\n\n"
                "ASK the user in every robot: frame size, thickness, cross tubes (position, width, rows) and what goes in the "
                "middle, with its holes. Bare numbers are mm; \"0.25 in\" also works. The robot center is on the origin. Changing the "
                "frame dimension moves the outline and the rows, but the number of holes is the count of each pattern: +2 for each "
                "inch of frame. Always aluminum. No slots, pockets or other modules. `cut_list` has the length of each tube, which stops before "
                "the corner where the wheel turns; never type these lengths by hand. `tubes_set` is the input of generate_set that draws the tubes."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the plate, used in the features"},
                    "frame": {**_LENGTH, "description": "Outside of the square frame, such as \"27 in\""},
                    "thickness": _LENGTH,
                    "wall": {**_LENGTH, "description": "Wall of the tubes, for `tubes_set`. Default 0.125 in"},
                    "tubes": {
                        "type": "array",
                        "description": "Cross tubes that lie on the plate, between the frame tubes",
                        "items": {"type": "object", "required": ["at", "width"], "properties": {
                            "along": {"type": "string", "enum": ["x", "y"], "description": "Default x"},
                            "at": {**_LENGTH, "description": "Middle of the tube, from the robot center"},
                            "width": _LENGTH,
                            "rows": {"type": "array", "description": "Rows from the middle of the tube. Default: 0 for 1 in wide, -0.5 and 0.5 in for 2 in wide"},
                        }},
                    },
                    "holes": {
                        "type": "array",
                        "description": "Holes of the middle, in groups of equal ones. The first of a group is placed from the origin, the others from it.",
                        "items": {"type": "object", "required": ["id", "diameter", "at"], "properties": {
                            "id": {"type": "string", "description": "Capital letters only, such as A. Its holes are A1, A2..."},
                            "diameter": _LENGTH,
                            "at": {"type": "array", "minItems": 1, "description": "[[x, y], ...]", "items": {"type": "array"}},
                        }},
                    },
                    "resume": {"type": "object", "description": "`features` of an answer that stopped midway"},
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["name", "frame", "thickness"],
            },
        ),
        Tool(
            name="lighten_plate",
            description=(
                "Cut triangular lightening pockets in a flat aluminum plate that is already in a Part Studio, parallel to Top, with "
                "one sketch and the community feature Part Lighten. It "
                "reads the plate as it is NOW, so holes, cutouts and outline changes the team made by hand count: a hole inside a "
                "triangle gets a ring and ribs to the corners and to the other holes, as published plates do. First call it without `create`: it spends 2 calls (3 when there are features below an earlier relief), "
                "changes nothing, and returns a drawing, weight, warnings and the holes that came or went since the last relief. Show "
                "them, and only after approval call it again with the same input and `create: true` (`calls_to_create`). If the plate "
                "has a relief made by this tool, the same sketch gets the new drawing, and lines drawn by hand in it are lost.\n\n"
                "Holes above it in the feature list get a wall by themselves, but one in the middle of a pocket floats, and Part Lighten "
                "warns: run this again, or the user draws a line to it in the sketch. Ask the user which tubes lie "
                "on the plate and which areas must stay full, such as under the battery. Bare numbers are mm; \"0.25 in\" also works."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                    "frame": {**_LENGTH, "description": "Outside of a square swerve frame centered on the origin, of 1 in tubes. Leave out for other plates"},
                    "tubes": {
                        "type": "array",
                        "description": "Other tubes that lie on the plate. Their strip stays full, and the triangles line up with the first",
                        "items": {"type": "object", "required": ["at", "width"], "properties": {
                            "along": {"type": "string", "enum": ["x", "y"], "description": "Default x"},
                            "at": {**_LENGTH, "description": "Middle of the tube, from the origin"},
                            "width": _LENGTH,
                        }},
                    },
                    "keep": {"type": "array", "items": {"type": "array"}, "description": "Areas that stay full: [[x min, y min, x max, y max], ...]"},
                    "side": {**_LENGTH, "description": "Side of the triangles. Default 6 in"},
                    "ribWidth": {**_LENGTH, "description": "Default 0.25 in, or 0.1875 in for plates thinner than 0.15 in"},
                    "reuse": {"type": "boolean", "description": "Plan again without reading the plate, 0 calls. Only when nobody touched it since the last plan and just the options change"},
                    "create": {"type": "boolean", "description": "Default false. true only after the user approved the plan"},
                },
                "required": ["documentId", "workspaceId", "elementId"],
            },
        ),
        Tool(
            name="generate_layout",
            description=(
                "Draw the layout (master sketch) of a robot or mechanism as FRCDesign.org teaches: drivetrain, bumper, floor, game piece, "
                "rollers, motors, gears, belts, chains, pivot, open and stowed. Do it before generate_set. WITHOUT documentId it sends "
                "NOTHING to Onshape and returns a drawing for the user to approve. WITH documentId, workspaceId and elementId of an empty "
                "Part Studio (only after approval) it creates native sketches, 1 call each. Use one small sketch for each subject, as top teams "
                "do: drivetrain, limits, game piece path, each mechanism, its drive. Never put plate shapes or screw holes here. The origin is the robot center on the floor. Side view (Right plane): [forward, up]. Top view (Top plane): "
                "[across, forward]. Bare numbers are mm. `at` is always measured from the origin; `from` is only what the dimension hangs "
                "from, so moving that one moves this. An item of the top view may hang from one of the side view: it follows its "
                "forward position."
            ),
            inputSchema={"type": "object", "required": ["items"], "properties": {
                "items": {"type": "array", "minItems": 1, "items": {"type": "object", "required": ["id"], "properties": {
                    "id": {"type": "string", "description": "Letters without accents and digits, such as roloCoral. It is the label of the drawing"},
                    "sketch": {"type": "string", "description": "Name of its sketch, such as Chassi lateral. A sketch has one view and hangs from the ones before it"},
                    "view": {"type": "string", "enum": ["side", "top"], "description": "Default side"},
                    "shape": {"type": "string", "enum": ["circle", "box", "line"], "description": "Default circle"},
                    "kind": {"type": "string", "enum": list(LAYOUT_KINDS), "description": "Color. Default shaft"},
                    "at": {"type": "array", "description": "Center of a circle or box, start of a line. null in one axis, or no `at`: same as `from`"},
                    "from": {"type": "string", "description": "An item above it. box.0 to box.3 are corners, counterclockwise from the lowest left; line.1 is its end. Default: the origin"},
                    "centers": {"type": "boolean", "description": "Dimension the center distance to `from`, for shafts joined by gears, belt or chain"},
                    "d": {**_LENGTH, "description": "Diameter of a circle. Pitch diameter for gears, sprockets and pulleys"},
                    "size": {"type": "array", "description": "[width, height] of a box. The id of a box above it means as long as the width of that box"},
                    "to": {"type": "array", "description": "End of a line. null in one axis: same as its start"},
                    "dashed": {"type": "boolean", "description": "Construction. Default true for frame, game and limit"},
                }}},
                "loops": {"type": "array", "description": "Belts and chains, around 2 pitch circles of the same sketch", "items": {
                    "type": "object", "required": ["around"], "properties": {
                        "around": {"type": "array", "items": {"type": "string"}}, "kind": {"type": "string", "enum": ["belt", "chain"]}}}},
                "states": {"type": "array", "description": "Other positions of what turns, such as stowed: each one is a sketch with dashed copies of circles, which follow the drawn position", "items": {
                    "type": "object", "required": ["name", "pivot", "angle", "items"], "properties": {
                        "name": {"type": "string", "description": "Name of its sketch, such as Intake recolhido"}, "pivot": {"type": "string"},
                        "angle": {"type": "number", "description": "Degrees from the drawn position, counterclockwise"},
                        "items": {"type": "array", "items": {"type": "string"}}}}},
                "resume": {"type": "object", "description": "`features` of the answer that stopped"},
                "documentId": {"type": "string"}, "workspaceId": {"type": "string"},
                "elementId": {"type": "string", "description": "Part Studio element ID"},
            }},
        ),
        Tool(
            name="generate_set",
            description=(
                "Design plates, tubes and spacers that fit together, from one master sketch on the Top or Right plane. WITHOUT documentId it "
                "sends NOTHING to Onshape: it returns a drawing, weights, screw grips and warnings, for the plan the user approves, and "
                "`calls`, what the model costs. WITH documentId, workspaceId and elementId of a Part Studio (without parts, or with their number in `existingParts`; only after "
                "approval) it creates native, editable features there, and a new assembly with every part in place, locked in one "
                "group. If it stops midway, such as at the limit of calls, call it again with the same input and `resume`. Moving a hole "
                "of the master sketch moves every part that uses it; heights (`z`) are numbers of each extrude and do not follow "
                "a change of thickness. It refuses parts in the same place and warns about loose parts, covered holes and screws "
                "across a gap.\n\n"
                "Bare numbers are mm; \"0.25 in\" also works. Holes come in groups shared by the parts: put holes that different "
                "parts use in different groups. All parts are parallel to `plane`, or tubes standing on it: no plate at 90 "
                "degrees, no holes in the side of a tube, and screws are only listed. `components` puts bearings, shafts, gears and motors "
                "of the library in the holes, in the same calls; they do not follow a hole that moves. There is one spacer in "
                "each hole of its groups. Ask the user which tube the team uses."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Name of the set"},
                    "plane": {"type": "string", "enum": ["Top", "Right"], "description": "Right for side plates, such as of an intake, elevator or arm: x is forward, y is up, z is to the right, so the plates go at both sides of z = 0. Default Top"},
                    "swerve": _SWERVE,
                    "layout": {"type": "object", "required": ["holes"], "description": "Ties holes to the layout of generate_layout, in the same Part Studio", "properties": {
                        "feature": {"type": "string", "description": "Feature id of its sketch on the same plane. Required to create"},
                        "holes": {"type": "object", "description": "{hole: circle of the layout}, such as {\"R1\": \"rolo\"}. `at` of the hole must be the same place"}}},
                    "holes": {
                        "type": "array", "minItems": 1,
                        "description": "Groups of equal holes. The first hole of a group is placed from the origin, the others from it.",
                        "items": {"type": "object", "required": ["id", "diameter", "at"], "properties": {
                            "id": {"type": "string", "description": "Letters only, such as A. Its holes are A1, A2..."},
                            "diameter": _LENGTH,
                            "at": {"type": "array", "minItems": 1, "description": "[[x, y], ...]", "items": {"type": "array"}},
                        }},
                    },
                    "plates": {
                        "type": "array",
                        "description": "As in generate_plate, which explains outline, ribs, ribWidth and cornerRadius. The pockets come from Part Lighten: `wall` (0.25 in) stays at the edge and around every hole. Equal plates are one item with more than one `z`.",
                        "items": {"type": "object", "required": ["name", "thickness", "holes"], "properties": {
                            "name": {"type": "string"},
                            "thickness": _LENGTH,
                            "holes": _GROUPS, "z": _HEIGHTS,
                            "outline": {"type": "array", "items": {"type": "array"}},
                            "ribs": {"type": "array", "items": {"type": "array"}},
                            **{k: _LENGTH for k in ("wall", "ribWidth", "cornerRadius")},
                            "material": _MATERIAL,
                        }},
                    },
                    "tubes": {
                        "type": "array",
                        "items": {"type": "object", "required": ["name", "at", "length", "width", "height", "wall"], "properties": {
                            "name": {"type": "string"},
                            "along": {"type": "string", "enum": ["x", "y", "z"], "description": "Default x. One along z takes no holes"},
                            "at": {"type": "array", "description": "[x, y] of the corner with the smallest x and y"},
                            "length": _LENGTH,
                            "width": {**_LENGTH, "description": "Seen from above, across the tube. Along x if the tube is along z"},
                            "height": {**_LENGTH, "description": "Along z. Along y if the tube is along z"},
                            "wall": _LENGTH,
                            "holes": _GROUPS, "z": _HEIGHTS, "material": _MATERIAL,
                        }},
                    },
                    "spacers": {
                        "type": "array",
                        "items": {"type": "object", "required": ["holes", "length"], "properties": {
                            "name": {"type": "string"},
                            "holes": _GROUPS, "z": _HEIGHTS,
                            "length": _LENGTH,
                            "od": {**_LENGTH, "description": "Default 0.375 in; required with `hex`"},
                            "bore": {**_LENGTH, "description": "Default: the diameter of its holes"},
                            "hex": {**_LENGTH, "description": "Shaft across the flats, for a hexagonal hole"},
                            "clearance": {**_LENGTH, "description": "Added to `hex`"},
                            "material": {**_MATERIAL, "description": "For the weight only. No default"},
                        }},
                    },
                    "components": {
                        "type": "array", "description": "Bought parts, one in each hole of its groups, standing along Z",
                        "items": {"type": "object", "required": ["part", "holes"], "properties": {
                            "part": {"type": "string", "description": "Name given in read_component, or one of: " + ", ".join(BUILT_IN)},
                            "name": {"type": "string"},
                            "holes": _GROUPS, "z": {**_HEIGHTS, "description": _HEIGHTS["description"] + ". Of its origin, if it was read with seat origin"},
                            "length": {**_LENGTH, "description": "Only for shafts"},
                            "flip": {"type": "boolean", "description": "Upside down, such as a flange on the other side"},
                            "turn": {"type": "number", "description": "Degrees about its axis"},
                        }},
                    },
                    "existingParts": {"type": "integer", "minimum": 0, "description": "Solids already in the Part Studio, such as those of another set on the same layout. Only the new ones go in the new assembly. Default 0"},
                    "resume": {"type": "object", "description": "`features` of the answer that stopped. Leave out the `failed` one if you deleted it"},
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Part Studio element ID"},
                },
                "required": ["name", "holes", "swerve"],
            },
        ),
        Tool(
            name="write_featurescript_feature",
            description=(
                "Paradigm escape hatch. Author an arbitrary FeatureScript custom "
                "feature (threads, helices, shells, drafts, sweeps along a path, "
                "patterns along a curve -- anything our primitives can't express) "
                "and apply it to a Part Studio in one call. The system creates a "
                "Feature Studio element in the same workspace, uploads your source, "
                "confirms it compiles, fetches the sourceMicroversionId, and "
                "instantiates a BTMFeature-134 with the correct "
                "`e{fs_eid}::m{microversion}` namespace.\n\n"
                "`featureScript` is a COMPLETE FS source file. Prelude: "
                "`FeatureScript 2931;\\nimport(path:\"onshape/std/geometry.fs\",version:\"2931.0\");`. "
                "Export exactly one `defineFeature(...)` whose binding name matches "
                "the `featureType` arg. Minimal worked example (offset plane):\n"
                "```\n"
                "FeatureScript 2931;\n"
                "import(path:\"onshape/std/geometry.fs\",version:\"2931.0\");\n"
                "annotation { \"Feature Type Name\" : \"My feat\" }\n"
                "export const myFeat = defineFeature(function(context is Context, id is Id, definition is map)\n"
                "    precondition { annotation{\"Name\":\"Offset\"} isLength(definition.offset, LENGTH_BOUNDS); }\n"
                "    {\n"
                "        opPlane(context, id + \"p\", {\"plane\": plane(vector(0,0,definition.offset), vector(0,0,1), vector(1,0,0))});\n"
                "    });\n"
                "```\n"
                "`parameters` is a list of `{id, type, value}` dicts to bind "
                "precondition variables. type ∈ {quantity, string, boolean, real}. "
                "For quantity, value is a unit-tagged string like \"25 mm\" or \"0.5 in\".\n\n"
                "This is the CHEAPEST way to make a part: write the whole part (body, holes, "
                "pockets, name and material with setProperty) in one source. 6 calls to create, 6 to "
                "change, with the check and one image included. To change a part, pass the "
                "`fsElementId` and `featureId` of the first answer: the same Feature Studio and "
                "feature are updated, and values the user typed stay. Do not call describe_part_studio "
                "or set_part_properties after it."
            ),
            inputSchema={
                "type": "object",
                "properties": {
                    "documentId": {"type": "string"},
                    "workspaceId": {"type": "string"},
                    "elementId": {"type": "string", "description": "Target Part Studio element ID"},
                    "featureType": {
                        "type": "string",
                        "description": "The exported defineFeature binding name. MUST match the `export const <name> = ...` in featureScript.",
                    },
                    "featureScript": {
                        "type": "string",
                        "description": "Complete FS source. Must start with `FeatureScript <N>;` where N is the current std library version (currently 2931).",
                    },
                    "featureName": {
                        "type": "string",
                        "description": "Human-readable name that shows up in the Onshape feature tree.",
                    },
                    "parameters": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "id": {"type": "string"},
                                "type": {
                                    "type": "string",
                                    "enum": ["quantity", "string", "boolean", "real"],
                                },
                                "value": {},
                            },
                            "required": ["id", "type"],
                        },
                        "description": "Bind precondition variables. Omit if the custom feature takes no inputs.",
                    },
                    "fsElementName": {
                        "type": "string",
                        "description": "Optional name for the Feature Studio element that carries the source. Defaults to ClaudeFS_<featureType>.",
                    },
                    "fsElementId": {
                        "type": "string",
                        "description": "Existing Feature Studio to overwrite with this source, instead of a new one.",
                    },
                    "featureId": {
                        "type": "string",
                        "description": "Existing feature to update in place. Needs fsElementId.",
                    },
                    "check": {
                        "type": "boolean",
                        "description": "Also return volume, area, box, full circles by diameter (a plain through hole has 2) and one iso image. 2 calls. Default true.",
                    },
                },
                "required": [
                    "documentId", "workspaceId", "elementId",
                    "featureType", "featureScript", "featureName",
                ],
            },
        ),
    ]


METERS_TO_INCHES = 1 / 0.0254

EXPORT_DIR = "/tmp/onshape-mcp-exports"


def _write_export_to_disk(result, element_id: str) -> str:
    """Persist a successful TranslationResult to EXPORT_DIR and return the path.

    Filename is prefixed with a timestamp + element ID prefix so a user running
    many exports can tell artifacts apart without relying on the translation id.
    Raises if called on a non-ok result.
    """
    import os
    import time

    if not result.ok or result.data is None:
        raise ValueError("Cannot write a failed translation result to disk")

    os.makedirs(EXPORT_DIR, exist_ok=True)
    ts = time.strftime("%Y%m%d-%H%M%S", time.localtime())
    base = result.filename or f"{result.translation_id}.{result.format_name.lower()}"
    # Keep filenames short and recognizable.
    short_elem = element_id[:8] if element_id else "x"
    # The name can come from someone else's public document: keep only its last part.
    safe_base = os.path.basename(base.replace("\\", "/")).replace(" ", "_") or "export"
    out_path = os.path.join(EXPORT_DIR, f"{ts}-{short_elem}-{safe_base}")
    with open(out_path, "wb") as f:
        f.write(result.data)
    return out_path


def _format_export_result(result, element_id: str) -> str:
    """Format a TranslationResult as the text body returned to the MCP client."""
    if not result.ok:
        return (
            f"Export FAILED ({result.state}).\n"
            f"Translation ID: {result.translation_id or '<none>'}\n"
            f"Format: {result.format_name}\n"
            f"Error: {result.error_message or 'unknown'}"
        )
    out_path = _write_export_to_disk(result, element_id)
    size = len(result.data)
    return (
        f"Export DONE.\n"
        f"Path: {out_path}\n"
        f"Size: {size} bytes\n"
        f"Format: {result.format_name}\n"
        f"Filename: {result.filename}\n"
        f"Translation ID: {result.translation_id}"
    )


def _enum_specific_hints(error_message: Optional[str]) -> list[str]:
    """Pattern-match known statusEnums in `error_message` and emit targeted
    recovery advice. Returns the empty list when nothing matches so the
    generic status-based hints stand alone.

    Each enum mapped here is one we've seen recur in dogfood AND for which
    the generic hint ("read error_message, retry") would have wasted >=3
    turns vs the targeted advice. Don't add an entry unless it clears that
    bar -- noisy hints train Claude to ignore them.
    """
    if not error_message:
        return []
    hits: list[str] = []

    # BOOLEAN_SUBTRACT_NO_OP: the cut feature regen succeeded but removed 0
    # volume from the target. By far the most common cause is an
    # extrude-cut whose direction points away from the material -- often
    # because the caller explicitly passed `forceOppositeDirection: false`
    # and bypassed the auto-flip on REMOVE+faceId (see efb8698 and the
    # extrude handler block).
    if "BOOLEAN_SUBTRACT_NO_OP" in error_message:
        hits.append(
            "BOOLEAN_SUBTRACT_NO_OP: the cut removed 0 volume. Most common "
            "cause is the extrude direction pointing away from material. "
            "If the sketch is on a picked face, call update_feature with "
            "`forceOppositeDirection: true` (or remove the explicit "
            "`forceOppositeDirection: false` you passed -- the auto-flip "
            "wants to fire) so the cut goes INTO the material."
        )

    # SKETCH_DIMENSION_MISSING_PARAMETER: a sketch dimension references a
    # variable name that isn't bound in any Variable Studio in this
    # workspace. The sketch IS in the tree with WARNING status, but the
    # dimension fell back to the literal seed value and is no longer
    # parametric. Generic WARNING hint mentions this enum but doesn't tell
    # the caller to actually create the VS first.
    if "SKETCH_DIMENSION_MISSING_PARAMETER" in error_message:
        hits.append(
            "SKETCH_DIMENSION_MISSING_PARAMETER: a constraint references a "
            "variable that no Variable Studio defines. Call "
            "create_variable_studio (once per workspace) + set_variable "
            "for the missing #name BEFORE re-applying the sketch -- otherwise "
            "the dimension keeps falling back to its literal seed and the "
            "parametric binding silently drops."
        )

    # SKETCH_SOLVE_FAILED / SKETCH_UNSOLVABLE_CONSTRAINT: the solver couldn't
    # satisfy the constraint set. Onshape's API does NOT surface per-constraint
    # diagnostics anywhere in the response (live-probed 2026-04-18; featureState
    # is just WARNING with no detail, entity geometry is still the seed values).
    # Best recovery is to add constraints in small groups via edit_sketch: a
    # failing group is rolled back and contains the offender. Typical culprits: mutually exclusive pairs (PARALLEL +
    # PERPENDICULAR on same entity pair), redundant positional constraints
    # (COINCIDENT chain over-specifying endpoints), or an arc whose endpoints
    # are already pinned by tangent lines to different circles.
    if ("SKETCH_SOLVE_FAILED" in error_message
            or "SKETCH_UNSOLVABLE_CONSTRAINT" in error_message):
        hits.append(
            "SKETCH_SOLVE_FAILED / SKETCH_UNSOLVABLE_CONSTRAINT: Onshape's solver "
            "couldn't satisfy the constraint set. Onshape's REST API does NOT "
            "return per-constraint diagnostics — silence here is a platform "
            "limit, not a missing feature. Recovery: create the sketch with the "
            "entities and few constraints, then add the rest in small groups "
            "with edit_sketch. A group that fails is undone automatically and "
            "contains the culprit. Most common triggers: mutually exclusive pairs "
            "(PARALLEL + PERPENDICULAR on the same pair of lines), redundant "
            "positional constraints (COINCIDENT chain over-specifying endpoints), "
            "or tangent lines forcing an arc into an impossible geometry. "
            "Always give each addConstraint an explicit `id` so bisection is "
            "tractable."
        )

    return hits


async def _inspect_solved_sketch(features_doc: dict, arguments: dict) -> dict:
    """Inspect a sketch with the coordinates of the solved model, else its seeds."""
    where = {
        "sketch_feature_id": arguments.get("sketchFeatureId"),
        "sketch_name": arguments.get("sketchName"),
    }
    script = _solved_geometry_script(_find_sketch(features_doc, **where))
    solved = None
    try:
        response = await featurescript_manager.evaluate(
            arguments["documentId"], arguments["workspaceId"], arguments["elementId"], script)
        value = _unwrap_fsvalue(response.get("result"))
        solved = value if isinstance(value, str) else None
    except Exception as e:  # noqa: BLE001 - the text says that these are seeds
        logger.warning(f"Could not read the solved sketch: {e}")
        reason = str(e).split(" | response body")[0]
        summary = _inspect_sketch_feature(features_doc, **where)
        summary["text"] += f"\n\nThe solved coordinates could not be read: {reason}"
        return summary
    return _inspect_sketch_feature(features_doc, solved_text=solved, **where)


def _short_changes(changes: dict) -> dict:
    """Drop the edge lists and long face lists: `summary` has the counts."""
    out = {k: v for k, v in changes.items() if k not in ("edges_added", "edges_removed")}
    for key in ("faces_added", "faces_removed"):
        if len(out.get(key) or []) > 12:
            out[key] = f"{len(out[key])} faces; pick ids with list_entities"
    return out


def _hints_for_result(result: FeatureApplyResult) -> list[str]:
    """Pick the `hints` list to attach to a tool response based on its status.

    Nudges Claude toward the next reflex: inspect what just happened, or
    recover from a failure, or notice when an FS custom feature would be
    cleaner than another layer of primitives. Keep each hint short and
    actionable; the downstream LLM reads these every turn.

    Order: enum-specific hints (when error_message names a known statusEnum)
    come FIRST so they're the first thing Claude reads, then the generic
    status-based hints follow.

    Rotation policy:
      - OK / INFO   -> none.
      - WARNING     -> read error_message, check VS for missing vars.
      - ERROR       -> update_feature or delete_feature_by_name + retry.
      - EXCEPTION   -> handled in `_exception_json`, not here.
      - UNKNOWN     -> conservative: suggest describe_part_studio to learn state.
    """
    status = result.status
    enum_hints = _enum_specific_hints(result.error_message)

    if result.rolled_back:
        return enum_hints + [
            "The change was undone: the feature tree is as it was before this "
            "call. A sketch that failed on creation was deleted, so its "
            "feature_id is gone: fix the cause and call create_sketch again. A "
            "sketch that failed on edit_sketch is back to its previous version."
        ]

    if status in ("OK", "INFO"):
        generic = []  # nothing to fix; a fixed text on every success is noise
    elif status == "WARNING":
        generic = [
            "Read error_message above for the diagnostic. If it references "
            "a missing variable (SKETCH_DIMENSION_MISSING_PARAMETER), "
            "set_variable it in the Variable Studio first.",
            "The feature IS in the tree with WARNING status — downstream tools "
            "may still build on it, but the parametric binding you intended "
            "may not be driving the geometry. Verify with describe_part_studio.",
        ]
    elif status == "ERROR":
        generic = [
            "Feature did NOT build. Either update_feature the same id with "
            "corrected params, or delete_feature_by_name and retry — do not "
            "add more features on top.",
            "Check error_message for the FS statusEnum (e.g. "
            "SKETCH_MISSING_LOCAL_REFERENCE, INCOMPATIBLE_FACE_ENTITY) — "
            "it names the constraint that rejected the feature.",
        ]
    else:
        # UNKNOWN / anything else
        generic = [
            "Feature status came back unrecognized; call describe_part_studio "
            "to see the current feature tree + body topology before proceeding."
        ]

    return enum_hints + generic


def _feature_apply_json(
    result: FeatureApplyResult,
    *,
    tool_name: Optional[str] = None,
    warnings: Optional[list[str]] = None,
    notes: Optional[list[str]] = None,
    hints: Optional[list[str]] = None,
) -> str:
    """Serialize a FeatureApplyResult as the structured JSON the MCP tool returns.

    All mutating Part Studio tool handlers route their response through this
    helper so the downstream LLM sees one consistent shape. Fields mirror the
    helper's result model; `raw` is omitted so the Onshape feature-state dump
    doesn't balloon the context window. `tool_name` is included so the LLM can
    tell which call produced a given record when logs get interleaved.

    `warnings` is for misuse signals the caller should heed (e.g. "you passed
    both plane and faceId; using faceId"). `notes` is for informational
    bookkeeping where the tool made a judgment call on the caller's behalf
    (e.g. "auto-set oppositeDirection=true because this REMOVE extrude is
    sketched on a picked face"). `hints` points at the next useful action
    (describe, retry, write_featurescript_feature, etc.) based on status;
    defaults are picked by `_hints_for_result` but callers can pass their
    own. All three are only emitted when non-empty so existing callers see
    a stable shape.
    """
    payload: dict[str, Any] = {
        "ok": result.ok,
        "status": result.status,
        "feature_id": result.feature_id,
        "feature_type": result.feature_type,
        "feature_name": result.feature_name,
        "error_message": result.error_message,
    }
    if result.rolled_back:
        payload["rolled_back"] = True
    if tool_name:
        payload["tool"] = tool_name
    if warnings:
        payload["warnings"] = list(warnings)
    if notes:
        payload["notes"] = list(notes)
    if result.changes is not None:
        # "git diff" for CAD — only present when the handler asked the
        # helper to track_changes. Topology-mutating tools default it on;
        # sketches default it off (sketches don't change body topology).
        payload["changes"] = _short_changes(result.changes)
    # Default status-based hints if the handler didn't override.
    hints_list = list(hints) if hints else _hints_for_result(result)
    if hints_list:
        payload["hints"] = hints_list
    return json.dumps(payload, indent=2)


# Standard datum plane deterministic ids. Anything else in a sketch's
# `sketchPlane` parameter signals the sketch was placed on a picked face.
_STANDARD_PLANE_IDS = frozenset({"JCC", "JDC", "JEC"})


async def _measures_and_image(payload: dict, where: tuple[str, str, str]) -> list[ImageContent]:
    """Put the measures of each body in `payload` and return one iso image. 2 calls."""
    try:
        payload["measures"] = await custom_feature_manager.check(*where)
    except Exception as e:  # FeatureScript has its own rate limit: mass properties still answer
        payload["check_error"] = str(e)
        try:
            payload["mass_properties"] = await measurement_manager.mass_properties_part_studio(*where)
        except Exception as e2:
            payload["check_error"] += f" | {e2}"
    try:
        view = (await shaded_view_manager.render_part_studio_views(*where, views=["iso"]))[0]
        return [ImageContent(type="image", mimeType="image/png",
                             data=base64.b64encode(get_image(view.image_id)).decode("ascii"))]
    except Exception as e:  # the model is already changed or checked: keep the rest of the answer
        payload["image_error"] = str(e)
        return []


async def _create_features(payload: dict, where: tuple[str, str, str], steps: list[dict], resume: dict | None = None, check: bool = True, later: int = 0) -> list[ImageContent]:
    """Create the features of a generator. Stops at the first one that is not OK.

    A step is a sketch ({key, name, plane, sketch: (entities, constraints)}) or an extrude
    ({key, name, extrude: key of its sketch} with `depth` for a new body, or `cut`: keys of the
    bodies to cut, all through or by `depth`; `start` is mm above the sketch), a linear pattern
    ({key, name, pattern: key of the feature, direction, distance, count}), or the Tube Converter
    ({key, name, convert: key of the bar, options}), or Part Lighten ({key, name, lighten: key of the
    sketch, plate: key of the plate, options, copies: keys of equal plates above it}). A step with `replace`, the feature it had, is
    updated in place, and put back if Onshape refuses the new one. A step with `volume` (mm3) must leave a part with it. The keys in
    `resume` exist already, and `later` is what the caller spends after this. `ext:<key>/` in a sketch ref points at the sketch of that step.
    """
    payload["features"] = done = dict(resume or {})
    client.require(sum(s["key"] not in done for s in steps) + 2 * check + later, "Este plano", resumes=True)
    for step in steps:
        if step["key"] in done:
            continue
        if "sketch" in step:
            entities, constraints = step["sketch"]
            builder = SketchBuilder(name=step["name"], plane=SketchPlane[step["plane"].upper()],
                                    plane_id=await partstudio_manager.get_plane_id(*where, step["plane"]))
            for entity in entities:
                builder.add_entity_spec(entity)
            for constraint in constraints:
                if "entities" in constraint:
                    refs = [re.sub(r"^ext:(\w+)/", lambda m: f"ext:{done[m[1]]}/", ref) for ref in constraint["entities"]]
                    constraint = {**constraint, "entities": refs}
                builder.add_constraint_spec(constraint)
            definition = builder.build()
        elif "convert" in step:
            definition = build_tube_converter(step["name"], done[step["convert"]], step["options"])
        elif "lighten" in step:
            definition = build_part_lighten(step["name"], done[step["plate"]], done[step["lighten"]],
                                             {**step["options"], "copies": [done[k] for k in step.get("copies", ())]})
        elif "pattern" in step:
            direction = re.sub(r"^ext:(\w+)/", lambda m: f"ext:{done[m[1]]}/", step["direction"])
            definition = LinearPatternBuilder(step["name"], step["distance"], step["count"], direction).add_feature(done[step["pattern"]]).build()
        else:
            cut = {"operation_type": ExtrudeType.REMOVE, "target_feature_ids": [done[k] for k in step["cut"]]} if "cut" in step else {}
            if cut and "depth" not in step:
                cut["end_type"] = ExtrudeEndType.THROUGH_ALL
            builder = ExtrudeBuilder(name=step["name"], sketch_feature_id=done[step["extrude"]], depth=step.get("depth", 1.0),
                                     start_offset=step.get("start") or None, **cut)
            definition = builder.build()
        old, change = step.get("replace"), {}
        if old:
            definition["feature"]["featureId"] = old["featureId"]
            change = {"operation": "update", "feature_id": old["featureId"]}
        try:
            result = await apply_feature_and_check(client, *where, definition, **change)
            if old and not result.ok:
                await apply_feature_and_check(client, *where, {"feature": old}, **change)
        except httpx.TimeoutException:
            payload.update(ok=False, failed=step["key"], error_message=(
                "Onshape took too long to answer. It may still have made this feature: the user looks at the feature list before "
                "anything else is sent"))
            return []
        except Exception as e:  # the features before this one exist: report them
            payload.update(ok=False, failed=step["key"], error_message=str(e))
            return []
        if result.feature_id and not result.rolled_back:
            done[step["key"]] = result.feature_id
        # Part Lighten says how much weight it took off as INFO
        if result.status != "OK" and not ("lighten" in step and result.ok):
            payload.update(ok=False, failed=step["key"], error_message=f"{result.status}: {result.error_message}")
            return []
    if not check:  # sketches only: nothing to measure
        return []
    images = await _measures_and_image(payload, where)
    measures = payload.get("measures")
    for step in steps:  # the converter stays green when it finds no bar, and a pattern can run the wrong way
        if "volume" in step and isinstance(measures, list) and not any(
                abs(m["volume_mm3"] / step["volume"] - 1) < 0.001 for m in measures):
            message = f"no part has the volume of the plan, {step['volume']:.0f} mm3: look at the image and at this feature"
            if "copies" in step:  # a set goes on to its assembly
                payload.setdefault("check", []).append(f"{step['name']}: {message}")
            else:
                payload.update(ok=False, failed=step["key"], error_message=message)
    return images


async def _assemble(payload: dict, where: tuple[str, str, str], name: str, bodies: int, components: list[dict], existing: int = 0, fix: bool = True) -> None:
    """Put every part of a Part Studio in a new assembly, where they are, and the components, locked in one group. 5 calls."""
    document_id, workspace_id, part_studio = where
    done = payload["features"]
    try:
        parts = [p for p in await partstudio_manager.get_parts(*where) if p.get("bodyType", "solid") == "solid"]
        if len(parts) != existing + bodies:
            raise ValueError(f"the Part Studio has {len(parts)} parts, and it had {existing} before the {bodies} of the plan: nothing was inserted")
        parts = parts[existing:]  # Onshape lists them in the order of the features
        if "assembly" not in done:
            done["assembly"] = (await assembly_manager.create_assembly(document_id, workspace_id, name))["id"]
        target = (document_id, workspace_id, done["assembly"])
        if "instances" not in done:
            rows = await _add_instances(assembly_manager, *target, [
                {"partStudioElementId": part_studio, "partId": p["partId"], "fixed": fix and i == 0} for i, p in enumerate(parts)] + components)
            done["instances"] = [r["instance_id"] for r in rows]
        if "group" not in done:
            result = await apply_assembly_feature_and_check(client, *target, build_mate_group(done["instances"], name))
            if result.status != "OK":
                raise ValueError(f"group: {result.status}: {result.error_message}")
            done["group"] = result.feature_id
    except Exception as e:  # the parts exist: report them
        payload.update(ok=False, failed="assembly", error_message=str(e))


async def _sketch_is_on_face(
    document_id: str,
    workspace_id: str,
    element_id: str,
    sketch_feature_id: str,
) -> bool:
    """Return True if the named sketch was placed on a picked face (vs a
    standard Front/Top/Right plane).

    Walks the sketch feature's `sketchPlane` parameter and checks whether the
    referenced deterministic id matches a default plane (JCC/JDC/JEC) or
    something else. Returns False on any lookup or shape error so callers
    fall back to legacy behavior rather than crash.
    """
    try:
        feats = await partstudio_manager.get_features(
            document_id, workspace_id, element_id
        )
        sketch = next(
            (
                f for f in feats.get("features", []) or []
                if f.get("featureId") == sketch_feature_id
            ),
            None,
        )
        if not sketch:
            return False
        for p in sketch.get("parameters", []) or []:
            if p.get("parameterId") != "sketchPlane":
                continue
            queries = p.get("queries") or []
            for q in queries:
                ids = q.get("deterministicIds") or []
                if not ids and q.get("queryString"):
                    return True
                for ent_id in ids:
                    if ent_id and ent_id not in _STANDARD_PLANE_IDS:
                        return True
        return False
    except Exception:  # noqa: BLE001
        return False


async def _resolve_face_id(arguments: dict, face_id: str) -> str:
    """Return a face reference for `face_query`, translating the feature_id of a plane.

    Onshape answers SKETCH_NO_PLANE when a feature_id is sent as a face ID.
    Feature IDs look like `FcAG0zh2X8AmlN0_0`; face IDs like `JHC`.
    """
    if not re.fullmatch(r"F\w{10,}_\d+", face_id):
        return face_id
    # A plane has one face, so a query needs no FeatureScript call (they are rate limited).
    doc = await partstudio_manager.get_features(
        arguments["documentId"], arguments["workspaceId"], arguments["elementId"])
    if any(f.get("featureId") == face_id and f.get("featureType") == "cPlane"
           for f in doc.get("features") or []):
        return f'query = qCreatedBy(makeId("{face_id}"), EntityType.FACE);'
    response = await featurescript_manager.evaluate(
        arguments["documentId"],
        arguments["workspaceId"],
        arguments["elementId"],
        "function(context is Context, queries) { return transientQueriesToStrings("
        f'evaluateQuery(context, qCreatedBy(makeId("{face_id}"), EntityType.FACE))); }}',
    )
    faces = [v["value"] for v in (response.get("result") or {}).get("value") or []]
    if len(faces) != 1:
        raise ValueError(
            f"Feature `{face_id}` has {len(faces)} faces, expected 1 (a plane). "
            "Pass a face ID from `list_entities`."
        )
    return faces[0]


async def _resolve_sketch_plane_id(
    arguments: dict,
) -> tuple[str, SketchPlane, list[str]]:
    """Figure out which deterministic ID to sketch on.

    Returns (plane_id, plane_enum, warnings). `faceId` wins when both are
    given. When `faceId` is used the enum is set to FRONT as a neutral
    placeholder — SketchBuilder.build() only consumes `plane_id` for the
    BTMIndividualQuery-138 parameter.
    """
    face_id = arguments.get("faceId")
    warnings: list[str] = []
    if face_id:
        if arguments.get("plane"):
            warnings.append(
                "Both `plane` and `faceId` provided; using `faceId`."
            )
        return await _resolve_face_id(arguments, face_id), SketchPlane.FRONT, warnings
    plane_name = arguments.get("plane", "Front")
    plane_enum = SketchPlane[plane_name.upper()]
    plane_id = await partstudio_manager.get_plane_id(
        arguments["documentId"],
        arguments["workspaceId"],
        arguments["elementId"],
        plane_name,
    )
    return plane_id, plane_enum, warnings


def _exception_json(
    error: BaseException,
    *,
    tool_name: Optional[str] = None,
    status_code: Optional[int] = None,
    hints: Optional[list[str]] = None,
) -> str:
    """Serialize an unexpected exception as the same structured shape.

    Used by mutating-tool handlers so clients never have to branch on whether
    the response was free text or JSON. `status` is "EXCEPTION" so callers can
    distinguish an Onshape-reported failure ("ERROR") from a plumbing failure.

    Default hints point Claude at `describe_part_studio` to rediscover the
    tree's current state -- an exception here usually means the feature
    wasn't even attempted on Onshape's side, so the prior state is intact.
    """
    msg = str(error) or type(error).__name__
    if status_code is not None:
        msg = f"HTTP {status_code}: {msg}"
    payload: dict[str, Any] = {
        "ok": False,
        "status": "EXCEPTION",
        "feature_id": "",
        "feature_type": "",
        "feature_name": "",
        "error_message": msg,
    }
    if tool_name:
        payload["tool"] = tool_name
    if status_code == 429 and not hints:
        hints = ["Rate limit, not a bad argument: do not change the parameters. Wait the "
                 "time in error_message. FeatureScript calls have their own limit, so other "
                 "tools can still work."]
    hints_list = list(hints) if hints else [
        "Tool call raised before Onshape received it -- the feature tree "
        "is unchanged from before this call. Call describe_part_studio to "
        "confirm, then retry with corrected params.",
        "HTTP 4xx usually means a bad tool-arg shape (missing required "
        "field, wrong type). Re-read the tool schema or ToolSearch the "
        "tool name for hints.",
    ]
    if hints_list:
        payload["hints"] = hints_list
    return json.dumps(payload, indent=2)


def _enrich_rectangular_body(
    planar_faces: list[dict],
) -> dict | None:
    """Compute enriched face data for rectangular solids (6 planar faces).

    Groups faces by normal axis, determines true outward normals,
    computes face dimensions, and adds directional labels.

    Returns None if the body doesn't appear to be a rectangular solid.
    """
    if len(planar_faces) != 6:
        return None

    # Group faces by dominant normal axis
    axis_groups: dict[str, list[dict]] = {"x": [], "y": [], "z": []}
    for face in planar_faces:
        abs_nx = abs(face["nx"])
        abs_ny = abs(face["ny"])
        abs_nz = abs(face["nz"])
        if abs_nx >= abs_ny and abs_nx >= abs_nz:
            axis_groups["x"].append(face)
        elif abs_ny >= abs_nx and abs_ny >= abs_nz:
            axis_groups["y"].append(face)
        else:
            axis_groups["z"].append(face)

    # Need exactly 2 faces per axis for a rectangular solid
    if not all(len(g) == 2 for g in axis_groups.values()):
        return None

    # Sort each axis pair by origin coordinate; determine outward normals
    faces_enriched: dict[str, dict] = {}
    bbox: dict[str, float] = {}

    axis_coord = {"x": "ox", "y": "oy", "z": "oz"}
    outward_labels = {
        "x": [("-X", "(-1, 0, 0)"), ("+X", "(+1, 0, 0)")],
        "y": [("-Y", "(0, -1, 0)"), ("+Y", "(0, +1, 0)")],
        "z": [("-Z", "(0, 0, -1)"), ("+Z", "(0, 0, +1)")],
    }

    for axis, group in axis_groups.items():
        coord_key = axis_coord[axis]
        sorted_faces = sorted(group, key=lambda f: f[coord_key])
        bbox[f"{axis}_min"] = sorted_faces[0][coord_key]
        bbox[f"{axis}_max"] = sorted_faces[1][coord_key]

        for i, face in enumerate(sorted_faces):
            label, outward = outward_labels[axis][i]
            faces_enriched[face["id"]] = {
                "label": label,
                "outward_normal": outward,
                "axis": axis,
                "is_max": i == 1,
            }

    # Compute body dimensions in inches
    lx = (bbox["x_max"] - bbox["x_min"]) * METERS_TO_INCHES
    ly = (bbox["y_max"] - bbox["y_min"]) * METERS_TO_INCHES
    lz = (bbox["z_max"] - bbox["z_min"]) * METERS_TO_INCHES

    # Compute face dimensions (the two dimensions perpendicular to face normal)
    face_dims = {"x": (ly, lz), "y": (lx, lz), "z": (lx, ly)}
    for face_id, data in faces_enriched.items():
        w, h = face_dims[data["axis"]]
        data["width"] = w
        data["height"] = h

    return {"dimensions": (lx, ly, lz), "faces": faces_enriched}


def _extract_offsets(arguments: dict, prefix: str) -> tuple[float, float, float] | None:
    """Extract XYZ offset tuple from tool arguments, returning None if all zero."""
    x = arguments.get(f"{prefix}OffsetX", 0)
    y = arguments.get(f"{prefix}OffsetY", 0)
    z = arguments.get(f"{prefix}OffsetZ", 0)
    if x == 0 and y == 0 and z == 0:
        return None
    return (x, y, z)


async def _create_mate(onshape_client, arguments: dict, mate_type: MateType) -> FeatureApplyResult:
    """Create two mate connectors and the mate that joins them.

    A connector placed with the default anchor that fails is tried again on the
    axis of the face, because CENTROID does not exist on a cylinder. If any step
    fails, the connectors made here are deleted, so the tree stays as it was.
    """
    where = (arguments["documentId"], arguments["workspaceId"], arguments["elementId"])
    mate_name = arguments.get("name") or f"{mate_type.value.capitalize()} mate"
    made: list[str] = []
    onshape_client.require(3, mate_name)

    async def apply(payload: dict) -> FeatureApplyResult:
        result = await apply_assembly_feature_and_check(onshape_client, *where, payload)
        if result.feature_id:
            made.append(result.feature_id)
        return result

    async def undo(keep: int = 0) -> bool:
        clean = True
        while len(made) > keep:
            try:
                await AssemblyManager(onshape_client).delete_feature(*where, made.pop())
            except Exception as e:  # noqa: BLE001
                logger.warning(f"Could not delete a leftover of {mate_name!r}: {e}")
                clean = False
        return clean

    async def connector(side: str, number: int) -> FeatureApplyResult:
        anchor = arguments.get(f"{side}Anchor")
        kept = len(made)
        for attempt in ([anchor] if anchor else ["CENTROID", "MID_AXIS_POINT"]):
            instance = arguments[f"{side}InstanceId"]
            mc = MateConnectorBuilder(
                name=f"{mate_name} - MC{number}",
                face_id=arguments[f"{side}FaceId"],
                occurrence_path=instance if isinstance(instance, list) else [instance],  # a list goes into a subassembly
            )
            mc.anchor = attempt
            offset = _extract_offsets(arguments, side)
            if offset:
                mc.set_translation(*offset)
            if number == 1 and arguments.get("rotation"):
                mc.set_rotation("ABOUT_Z", arguments["rotation"])
            if number == 1 and arguments.get("flip"):
                mc.set_flip_primary(True)
            result = await apply(mc.build())
            if result.ok:
                break
            await undo(kept)
        return result

    try:
        result = await connector("first", 1)
        ids = [result.feature_id]
        if result.ok:
            result = await connector("second", 2)
            ids.append(result.feature_id)
        if result.ok:
            mate = MateBuilder(name=mate_name, mate_type=mate_type)
            mate.set_first_connector(ids[0])
            mate.set_second_connector(ids[1])
            low, high = arguments.get("minLimit"), arguments.get("maxLimit")
            if (low is None) != (high is None):
                raise ValueError("pass minLimit and maxLimit together")
            if low is not None:
                mate.set_limits(low, high)
            result = await apply(mate.build())
    except Exception:
        await undo()
        raise
    if result.status == "ERROR":
        result.rolled_back = await undo()
    return result


_MATE_TOOLS = {
    "create_fastened_mate": MateType.FASTENED,
    "create_revolute_mate": MateType.REVOLUTE,
    "create_slider_mate": MateType.SLIDER,
    "create_cylindrical_mate": MateType.CYLINDRICAL,
}


_VERSION_READ_TOOLS = frozenset(
    {"get_parts", "get_features", "get_mass_properties", "get_bounding_box",
     "get_body_details", "describe_part_studio"}
)


def _need_swerve(arguments: dict) -> None:
    given = arguments.get("swerve")
    if given is not False and not isinstance(given, dict):
        raise ValueError('pass `swerve`: {"frame": "27 in"} on a swerve robot, or false if it has none. Ask the user. Nothing was sent')


async def _plan_check(arguments: dict, where: tuple) -> dict:
    """check_plan with the generators, the memory and, only if asked, new reads."""
    _need_swerve(arguments)
    plans = [make(arguments[key]) for key, make in (("set", generate_set), ("belts", generate_belts)) if arguments.get(key)]
    if any(where) and not all(where) and not (all(where[:2]) and arguments.get("insert")):
        raise ValueError("pass documentId, workspaceId and elementId together")
    with remembering("read" if arguments.get("readMissing") else "only") as recall:
        try:
            definition = await assembly_manager.get_assembly_definition(*where) if where[2] else None
        except NotRemembered:
            return {"clear": False, "not_remembered": {"assembly": "1 call, and then 1 for each Part Studio in it: pass readMissing"}}
        out = await check_plan(MeshStore(client, *where[:2]), definition, arguments, plans)
    if recall.dates:
        out["assembly_read_on"] = min(recall.dates)
    return out


def _spent_line(sent: int) -> str:
    now = balance()
    text = f"API do Onshape: {sent} chamada{'s' * (sent != 1)} nesta ação"
    if "left" in now:
        text += f"; saldo do ano: {now['left']} de {now['limit']}"
    if "plan" in now:
        text += f"; plano \"{now['plan']['name']}\": {now['plan']['spent']} de {now['plan']['calls']}"
    return text


@app.call_tool()
async def dispatch(name: str, arguments: Any) -> list[TextContent | ImageContent]:
    """Run a tool and say what it cost."""
    before = client.sent
    current_tool.set(name)
    if name in _REMEMBERING_TOOLS:
        fresh = bool(arguments.get("fresh"))
        with remembering("fresh" if fresh else "read") as recall:
            out = list(await call_tool(name, {k: v for k, v in arguments.items() if k != "fresh"}))
        if recall.dates:
            out.append(TextContent(type="text", text=memory_note(recall.dates)))
    else:
        out = list(await call_tool(name, arguments))
    # shortcut: tools that run at the same time share this count, count by task if that starts to matter
    if client.sent > before:
        out.append(TextContent(type="text", text=_spent_line(client.sent - before)))
    return out


async def call_tool(name: str, arguments: Any) -> list[TextContent | ImageContent]:
    """Handle tool calls."""

    if name in _VERSION_READ_TOOLS:
        version_id = arguments.get("versionId")
        microversion_id = arguments.get("microversionId")
        if version_id and microversion_id:
            return [TextContent(type="text", text="Error: pass versionId or microversionId, not both")]
        if version_id or microversion_id:
            # Re-dispatch inside a version-read scope: the client rewrites the /w/
            # placeholder to /v/ (or /m/) and blocks writes.
            inner = {
                k: v for k, v in arguments.items()
                if k not in ("versionId", "microversionId", "linkDocumentId")
            }
            inner.setdefault("workspaceId", "version-read")
            with client.version_read(
                arguments["documentId"],
                version_id or microversion_id,
                arguments.get("linkDocumentId"),
                kind="v" if version_id else "m",
            ):
                return await call_tool(name, inner)
        if not arguments.get("workspaceId"):
            return [TextContent(type="text", text="Error: pass workspaceId or versionId")]

    if name == "create_sketch_rectangle":
        try:
            plane_id, plane, warnings = await _resolve_sketch_plane_id(arguments)
            sketch = SketchBuilder(
                name=arguments.get("name", "Sketch"), plane=plane, plane_id=plane_id
            )
            sketch.add_rectangle(
                corner1=tuple(arguments["corner1"]),
                corner2=tuple(arguments["corner2"]),
                variable_width=arguments.get("variableWidth"),
                variable_height=arguments.get("variableHeight"),
            )

            result = await apply_feature_and_check(
                client,
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                sketch.build(),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name, warnings=warnings))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating sketch rectangle")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_rounded_rectangle_sketch":
        try:
            plane_id, plane, warnings = await _resolve_sketch_plane_id(arguments)
            sketch = SketchBuilder(
                name=arguments.get("name", "Sketch"), plane=plane, plane_id=plane_id
            )
            sketch.add_rounded_rectangle(
                corner1=tuple(arguments["corner1"]),
                corner2=tuple(arguments["corner2"]),
                corner_radius=arguments["cornerRadius"],
            )
            result = await apply_feature_and_check(
                client,
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                sketch.build(),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name, warnings=warnings))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating rounded rectangle sketch")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_extrude":
        try:
            raw_op = arguments.get("operationType", "NEW")
            try:
                op_type = ExtrudeType[raw_op]
            except KeyError:
                return [TextContent(type="text", text=_exception_json(
                    ValueError(
                        f"Invalid operationType {raw_op!r}; must be NEW | ADD | REMOVE | INTERSECT"
                    ),
                    tool_name=name,
                ))]
            raw_end = arguments.get("endType", "BLIND")
            try:
                end_type = ExtrudeEndType[raw_end]
            except KeyError:
                return [TextContent(type="text", text=_exception_json(
                    ValueError(
                        f"Invalid endType {raw_end!r}; must be BLIND | SYMMETRIC | THROUGH_ALL"
                    ),
                    tool_name=name,
                ))]
            # Smart default for the silent-no-op trap (dogfooder #7): a REMOVE
            # extrude on a sketch placed on a picked face cuts AWAY from the
            # face by default, which means cutting into air -- Onshape returns
            # `INFO: nothing to cut`, helper reports ok=true, Claude moves on
            # unaware. When `oppositeDirection` isn't passed explicitly AND
            # the operation is REMOVE AND the sketch lives on a picked face,
            # default to True so the cut goes INTO material. Surface a `notes`
            # entry in the response so callers see what got auto-decided.
            # Auto-flip oppositeDirection on REMOVE+faceId. Earlier the check
            # gated on `"oppositeDirection" in arguments` — but MCP clients
            # fill schema defaults before dispatch, so `{oppositeDirection:
            # false}` could arrive even when the LLM omitted the field. We
            # now treat None and absent the same, and auto-flip on REMOVE+
            # faceId unless the caller explicitly opts out via
            # `forceOppositeDirection` (rare override for cutting through
            # from underneath). The tool schema no longer declares a False
            # default so clean clients don't auto-fill.
            opp_raw = arguments.get("oppositeDirection")
            force_flag = arguments.get("forceOppositeDirection")  # explicit override
            opp = bool(opp_raw) if opp_raw is not None else False
            notes: list[str] = []
            if end_type != ExtrudeEndType.THROUGH_ALL and "depth" not in arguments:
                return [TextContent(type="text", text=_exception_json(
                    ValueError("depth is required unless endType is THROUGH_ALL"), tool_name=name))]
            # A cut to both sides has no wrong direction, so it skips the lookup, which costs a call.
            if op_type == ExtrudeType.REMOVE and force_flag is None and end_type == ExtrudeEndType.BLIND:
                on_face = await _sketch_is_on_face(
                    arguments["documentId"],
                    arguments["workspaceId"],
                    arguments["elementId"],
                    arguments["sketchFeatureId"],
                )
                if on_face:
                    opp = True
                    notes.append(
                        "auto-set oppositeDirection=true because this REMOVE "
                        "extrude is sketched on a picked face — cutting INTO "
                        "the material, not out into air. Pass "
                        "`forceOppositeDirection: false` to override and "
                        "extrude away from the face (e.g. cutting through "
                        "from underneath)."
                    )
            elif force_flag is not None:
                opp = bool(force_flag)
                notes.append(
                    f"forceOppositeDirection={bool(force_flag)} honored explicitly; "
                    "auto-detect skipped. Only use this when you need the non-default "
                    "direction on a REMOVE-on-face cut."
                )

            extrude = ExtrudeBuilder(
                name=arguments.get("name", "Extrude"),
                sketch_feature_id=arguments["sketchFeatureId"],
                operation_type=op_type,
                opposite_direction=opp,
                end_type=end_type,
                start_offset=arguments.get("startOffset"),
                region_points=arguments.get("regionPoints"),
                target_feature_ids=arguments.get("targetFeatureIds"),
            )
            extrude.set_depth(arguments.get("depth", 1), variable_name=arguments.get("variableDepth"))

            result = await apply_feature_and_check(
                client,
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                extrude.build(),
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(
                result, tool_name=name, notes=notes,
            ))]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error creating extrude: {e.response.status_code} - {e.response.text[:500]}")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating extrude")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_thicken":
        try:
            op_type = ThickenType[arguments.get("operationType", "NEW")]
            thicken = ThickenBuilder(
                name=arguments.get("name", "Thicken"),
                sketch_feature_id=arguments["sketchFeatureId"],
                operation_type=op_type,
            )
            thicken.set_thickness(
                arguments["thickness"], variable_name=arguments.get("variableThickness")
            )
            if arguments.get("midplane"):
                thicken.set_midplane(True)
            if arguments.get("oppositeDirection"):
                thicken.set_opposite_direction(True)

            # ThickenBuilder returns a bare feature dict; wrap it in {"feature": ...}
            # so apply_feature_and_check POSTs the expected envelope.
            result = await apply_feature_and_check(
                client,
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                {"feature": thicken.build()},
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except KeyError:
            return [TextContent(type="text", text=_exception_json(
                ValueError("Invalid operationType; must be NEW | ADD | REMOVE | INTERSECT"),
                tool_name=name,
            ))]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error creating thicken: {e.response.status_code} - {e.response.text[:500]}")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating thicken")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "get_variables":
        try:
            variables = await variable_manager.get_variables(
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"]
            )

            var_list = "\n".join(
                [
                    f"- {var.name} = {var.expression}"
                    + (f" ({var.description})" if var.description else "")
                    for var in variables
                ]
            )

            return [
                TextContent(
                    type="text",
                    text=(
                        f"Variables in Part Studio:\n{var_list}"
                        if var_list
                        else "No variables found"
                    ),
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(
                f"API error getting variables: {e.response.status_code} - {e.response.text[:500]}"
            )
            return [
                TextContent(
                    type="text",
                    text=f"Error getting variables: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error getting variables")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting variables: {str(e)}",
                )
            ]

    elif name == "create_variable_studio":
        try:
            vs_eid = await variable_manager.create_variable_studio(
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["name"],
            )
            return [
                TextContent(
                    type="text",
                    text=(
                        f"Created Variable Studio '{arguments['name']}'\n"
                        f"Element ID: {vs_eid}\n"
                        f"Use this ID as elementId for set_variable and get_variables."
                    ),
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(
                f"API error creating Variable Studio: {e.response.status_code} - {e.response.text[:500]}"
            )
            return [
                TextContent(
                    type="text",
                    text=f"Error creating Variable Studio: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error creating Variable Studio")
            return [
                TextContent(
                    type="text",
                    text=f"Error creating Variable Studio: {str(e)}",
                )
            ]

    elif name == "set_variable":
        try:
            if rows := arguments.get("variables"):
                await variable_manager.set_variables(arguments["documentId"], arguments["workspaceId"], arguments["elementId"], rows)
                return [TextContent(type="text", text="Set " + ", ".join(f"{r['name']} = {r['expression']}" for r in rows))]
            await variable_manager.set_variable(
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                arguments["name"],
                arguments["expression"],
                arguments.get("description"),
                arguments.get("type"),
            )

            return [
                TextContent(
                    type="text",
                    text=(
                        f"Set variable '{arguments['name']}' = {arguments['expression']} "
                        "in Variable Studio "
                        f"{arguments['elementId']}"
                    ),
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(
                f"API error setting variable: {e.response.status_code} - {e.response.text[:500]}"
            )
            hint = ""
            if e.response.status_code == 404:
                hint = (
                    " 404 usually means elementId is a Part Studio, not a "
                    "Variable Studio -- call create_variable_studio first."
                )
            return [
                TextContent(
                    type="text",
                    text=(
                        f"Error setting variable: API returned {e.response.status_code}: {e}. "
                        f"Check the variable expression format (e.g., '0.75 in').{hint}"
                    ),
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error setting variable")
            return [
                TextContent(
                    type="text",
                    text=f"Error setting variable: {str(e)}",
                )
            ]

    elif name == "get_features":
        try:
            features = await partstudio_manager.get_features(
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"]
            )

            return [TextContent(type="text", text=f"Features data: {features}")]
        except httpx.HTTPStatusError as e:
            logger.error(
                f"API error getting features: {e.response.status_code} - {e.response.text[:500]}"
            )
            return [
                TextContent(
                    type="text",
                    text=f"Error getting features: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error getting features")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting features: {str(e)}",
                )
            ]

    elif name == "delete_feature":
        try:
            element_type = arguments.get("elementType", "PARTSTUDIO")
            if element_type == "ASSEMBLY":
                await assembly_manager.delete_feature(
                    arguments["documentId"], arguments["workspaceId"], arguments["elementId"], arguments["featureId"],
                )
            else:
                await partstudio_manager.delete_feature(
                    arguments["documentId"], arguments["workspaceId"], arguments["elementId"], arguments["featureId"],
                )
            # Delete has no featureStatus to report, but we use the same
            # contract shape as the mutating handlers so LLM callers don't
            # have to branch on whether the response is text vs JSON.
            payload = {
                "ok": True,
                "status": "OK",
                "feature_id": arguments["featureId"],
                "feature_type": element_type.lower(),
                "feature_name": "",
                "error_message": None,
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error deleting feature")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "delete_feature_by_name":
        try:
            target_name = arguments["name"]
            features_doc = await partstudio_manager.get_features(
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
            )
            features = features_doc.get("features") or []
            matches = [
                f for f in features
                if f.get("name") == target_name and f.get("featureId")
            ]
            if not matches:
                available = sorted({f.get("name", "") for f in features if f.get("name")})
                return [TextContent(type="text", text=_exception_json(
                    ValueError(
                        f"No feature named {target_name!r} in this element. "
                        f"Available names: {available}"
                    ),
                    tool_name=name,
                ))]
            if len(matches) > 1:
                ids = [f.get("featureId") for f in matches]
                return [TextContent(type="text", text=_exception_json(
                    ValueError(
                        f"{len(matches)} features named {target_name!r}; "
                        f"cannot disambiguate. Use delete_feature with a "
                        f"specific featureId. Matching ids: {ids}"
                    ),
                    tool_name=name,
                ))]
            deleted = matches[0]
            deleted_fid = deleted["featureId"]
            await partstudio_manager.delete_feature(
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                deleted_fid,
            )
            payload = {
                "ok": True,
                "status": "OK",
                "feature_id": deleted_fid,
                "feature_type": deleted.get("featureType") or deleted.get("btType", ""),
                "feature_name": target_name,
                "error_message": None,
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error in delete_feature_by_name")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "update_feature":
        try:
            if arguments.get("features"):
                if arguments.get("elementType") == "ASSEMBLY":
                    raise ValueError("`features` is for a Part Studio: change mates one at a time")
                payload = {"tool": name, **await update_features_and_check(
                    client, arguments["documentId"], arguments["workspaceId"], arguments["elementId"], arguments["features"])}
                return [TextContent(type="text", text=json.dumps(payload, indent=2, ensure_ascii=False))]
            result = await update_feature_params_and_check(
                client,
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                arguments["featureId"],
                arguments["updates"],
                element_type=arguments.get("elementType", "PARTSTUDIO"),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error updating feature")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "list_documents":
        try:
            # Map filter type to API value
            filter_map = {"all": None, "owned": "1", "created": "4", "shared": "5"}
            filter_type = filter_map.get(arguments.get("filterType", "all"))

            documents = await document_manager.list_documents(
                filter_type=filter_type,
                sort_by=arguments.get("sortBy", "modifiedAt"),
                sort_order=arguments.get("sortOrder", "desc"),
                limit=arguments.get("limit", 20),
            )

            if not documents:
                return [TextContent(type="text", text="No documents found")]

            doc_list = "\n\n".join(
                [
                    f"**{doc.name}**\n"
                    f"  ID: {doc.id}\n"
                    f"  Modified: {doc.modified_at}\n"
                    f"  Owner: {doc.owner_name or doc.owner_id}"
                    + (f"\n  Description: {doc.description}" if doc.description else "")
                    for doc in documents
                ]
            )

            return [
                TextContent(type="text", text=f"Found {len(documents)} document(s):\n\n{doc_list}")
            ]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error listing documents: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error listing documents: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error listing documents")
            return [
                TextContent(
                    type="text",
                    text=f"Error listing documents: {str(e)}",
                )
            ]

    elif name == "search_documents":
        try:
            documents = await document_manager.search_documents(
                query=arguments["query"], limit=arguments.get("limit", 20)
            )

            if not documents:
                return [
                    TextContent(
                        type="text", text=f"No documents found matching '{arguments['query']}'"
                    )
                ]

            doc_list = "\n\n".join(
                [
                    f"**{doc.name}**\n" f"  ID: {doc.id}\n" f"  Modified: {doc.modified_at}"
                    for doc in documents
                ]
            )

            return [
                TextContent(
                    type="text",
                    text=f"Found {len(documents)} document(s) matching '{arguments['query']}':\n\n{doc_list}",
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error searching documents: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error searching documents: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error searching documents")
            return [
                TextContent(
                    type="text",
                    text=f"Error searching documents: {str(e)}",
                )
            ]

    elif name == "get_document":
        try:
            doc = await document_manager.get_document(arguments["documentId"])

            return [
                TextContent(
                    type="text",
                    text=f"**{doc.name}**\n"
                    f"ID: {doc.id}\n"
                    f"Created: {doc.created_at}\n"
                    f"Modified: {doc.modified_at}\n"
                    f"Owner: {doc.owner_name or doc.owner_id}\n"
                    f"Public: {doc.public}"
                    + (f"\nDescription: {doc.description}" if doc.description else ""),
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error getting document: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting document: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error getting document")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting document: {str(e)}",
                )
            ]

    elif name == "get_document_summary":
        try:
            summary = await document_manager.get_document_summary(arguments["documentId"])

            doc = summary["document"]
            workspaces = summary["workspaces"]

            # Build summary text
            text_parts = [
                f"**{doc.name}**",
                f"ID: {doc.id}",
                f"Modified: {doc.modified_at}",
                "",
                f"Workspaces: {len(workspaces)}",
            ]

            for ws_detail in summary["workspace_details"]:
                ws = ws_detail["workspace"]
                elements = ws_detail["elements"]

                text_parts.append(f"\n**Workspace: {ws.name}**")
                text_parts.append(f"  ID: {ws.id}")
                text_parts.append(f"  Elements: {len(elements)}")

                if elements:
                    text_parts.append("  Element types:")
                    elem_types = {}
                    for elem in elements:
                        elem_types[elem.element_type] = elem_types.get(elem.element_type, 0) + 1

                    for elem_type, count in elem_types.items():
                        text_parts.append(f"    - {elem_type}: {count}")

            return [TextContent(type="text", text="\n".join(text_parts))]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error getting document summary: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting document summary: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error getting document summary")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting document summary: {str(e)}",
                )
            ]

    elif name == "find_part_studios":
        try:
            part_studios = await document_manager.find_part_studios(
                arguments["documentId"],
                arguments["workspaceId"],
                name_pattern=arguments.get("namePattern"),
            )

            if not part_studios:
                pattern_msg = (
                    f" matching '{arguments['namePattern']}'"
                    if arguments.get("namePattern")
                    else ""
                )
                return [TextContent(type="text", text=f"No Part Studios found{pattern_msg}")]

            ps_list = "\n".join([f"- **{ps.name}** (ID: {ps.id})" for ps in part_studios])

            pattern_msg = (
                f" matching '{arguments['namePattern']}'" if arguments.get("namePattern") else ""
            )
            return [
                TextContent(
                    type="text",
                    text=f"Found {len(part_studios)} Part Studio(s){pattern_msg}:\n\n{ps_list}",
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error finding part studios: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error finding part studios: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error finding part studios")
            return [
                TextContent(
                    type="text",
                    text=f"Error finding part studios: {str(e)}",
                )
            ]

    elif name == "get_parts":
        try:
            parts = await partstudio_manager.get_parts(
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"]
            )

            if not parts:
                return [TextContent(type="text", text="No parts found in Part Studio")]

            parts_list = []
            for i, part in enumerate(parts, 1):
                part_info = f"**Part {i}: {part.get('name', 'Unnamed')}**"
                if "partId" in part:
                    part_info += f"\n  Part ID: {part['partId']}"
                if "bodyType" in part:
                    part_info += f"\n  Body Type: {part['bodyType']}"
                if "state" in part:
                    part_info += f"\n  State: {part['state']}"
                parts_list.append(part_info)

            return [
                TextContent(
                    type="text", text=f"Found {len(parts)} part(s):\n\n" + "\n\n".join(parts_list)
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error getting parts: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting parts: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error getting parts")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting parts: {str(e)}",
                )
            ]

    elif name == "get_elements":
        try:
            elements = await document_manager.get_elements(
                arguments["documentId"],
                arguments["workspaceId"],
                element_type=arguments.get("elementType"),
            )

            if not elements:
                type_msg = (
                    f" of type '{arguments['elementType']}'" if arguments.get("elementType") else ""
                )
                return [TextContent(type="text", text=f"No elements found{type_msg}")]

            elem_list = []
            for elem in elements:
                elem_info = f"**{elem.name}**"
                elem_info += f"\n  ID: {elem.id}"
                elem_info += f"\n  Type: {elem.element_type}"
                if elem.data_type:
                    elem_info += f"\n  Data Type: {elem.data_type}"
                elem_list.append(elem_info)

            type_msg = (
                f" of type '{arguments['elementType']}'" if arguments.get("elementType") else ""
            )
            return [
                TextContent(
                    type="text",
                    text=f"Found {len(elements)} element(s){type_msg}:\n\n"
                    + "\n\n".join(elem_list),
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error getting elements: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting elements: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error getting elements")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting elements: {str(e)}",
                )
            ]

    elif name == "get_assembly":
        try:
            assembly_data = await assembly_manager.get_assembly_definition(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
            )

            root_assembly = assembly_data.get("rootAssembly", {})
            instances = root_assembly.get("instances", [])

            if not instances:
                return [TextContent(type="text", text="No instances found in assembly")]

            fixed = {o["path"][0] for o in root_assembly.get("occurrences", [])
                     if o.get("fixed") and len(o.get("path") or []) == 1}
            instance_list = []
            for i, instance in enumerate(instances, 1):
                inst_info = f"**Instance {i}: {instance.get('name', 'Unnamed')}**"
                inst_info += f"\n  ID: {instance.get('id', 'N/A')}"
                inst_info += f"\n  Type: {instance.get('type', 'N/A')}"
                if "partId" in instance:
                    inst_info += f"\n  Part ID: {instance['partId']}"
                if "elementId" in instance:
                    inst_info += f"\n  Element ID: {instance['elementId']}"
                # Linked parts live in other documents; without these the source can't be found.
                if "documentId" in instance:
                    inst_info += f"\n  Document ID: {instance['documentId']}"
                if instance.get("documentVersion"):
                    inst_info += f"\n  Document Version: {instance['documentVersion']}"
                if "suppressed" in instance:
                    inst_info += f"\n  Suppressed: {instance['suppressed']}"
                if instance.get("id") in fixed:
                    inst_info += "\n  Fixed: True"
                instance_list.append(inst_info)

            return [
                TextContent(
                    type="text",
                    text=(
                        f"Assembly Structure:\n\n"
                        f"Found {len(instances)} instance(s):\n\n" + "\n\n".join(instance_list)
                    ),
                )
            ]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error getting assembly: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting assembly: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error getting assembly")
            return [
                TextContent(
                    type="text",
                    text=f"Error getting assembly: {str(e)}",
                )
            ]

    elif name == "copiar_documento":
        try:
            link = parse_document_url(arguments["url"])
        except ValueError as e:
            return [TextContent(type="text", text=f"Error: {e}")]
        try:
            did, kind, ref_id = link["document_id"], link["kind"], link["ref_id"]
            warning = ""
            if kind in ("v", "m"):
                label = "version" if kind == "v" else "microversion"
                if not arguments.get("copiarWorkspacePrincipal", False):
                    return [TextContent(type="text", text=(
                        f"Not copied: this link points to a {label} (/{kind}/), and Onshape can only "
                        "copy workspaces. Copying the exact version would need a new workspace "
                        "branched from it inside the source document, which requires write access "
                        "you normally don't have on someone else's public document. Call again "
                        "with copiarWorkspacePrincipal=true to copy the document's main workspace "
                        f"instead (its current state may differ from this {label})."
                    ))]
                warning = (
                    f"\nWarning: the link pointed to a {label}; the main workspace was copied "
                    f"instead, and its current state may differ from that {label}."
                )
            workspace_id = ref_id if kind == "w" else await document_manager.get_default_workspace_id(did)
            copy = await document_manager.copy_workspace(did, workspace_id, arguments.get("novoNome"))
            new_did, new_wid = copy.get("newDocumentId"), copy.get("newWorkspaceId")
            return [TextContent(type="text", text=(
                f"Copied to a new private document: {copy.get('newDocumentName') or '(unnamed)'}\n"
                f"Document ID: {new_did}\nWorkspace ID: {new_wid}\n"
                f"Link: https://cad.onshape.com/documents/{new_did}/w/{new_wid}{warning}"
            ))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error copying document: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            logger.exception("Unexpected error copying document")
            return [TextContent(type="text", text=f"Error copying document: {e}")]

    elif name == "editar_documento":
        if arguments.get("nome") is None and arguments.get("descricao") is None:
            return [TextContent(type="text", text="Error: pass nome and/or descricao")]
        try:
            doc = await document_manager.update_document(
                arguments["documentId"],
                name=arguments.get("nome"),
                description=arguments.get("descricao"),
            )
            return [TextContent(type="text", text=(
                f"Document updated: {doc.get('name', '')}\n"
                f"Document ID: {arguments['documentId']}\n"
                f"Description: {doc.get('description', '')}"
            ))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error updating document: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            logger.exception("Unexpected error updating document")
            return [TextContent(type="text", text=f"Error updating document: {e}")]

    elif name == "create_document":
        try:
            doc = await document_manager.create_document(
                name=arguments["name"],
                description=arguments.get("description"),
                is_public=arguments.get("isPublic", False),
            )

            workspace_id: Optional[str] = None
            part_studio_id: Optional[str] = None
            part_studio_name: Optional[str] = None
            try:
                workspaces = await document_manager.get_workspaces(doc.id)
                # WorkspaceInfo uses `is_main` as the Python field name
                # (aliased from Onshape's `isMain` JSON). Pydantic v2
                # doesn't expose the alias as an attribute on the
                # instance, so use the python name.
                main_ws = next((w for w in workspaces if w.is_main), None) or (
                    workspaces[0] if workspaces else None
                )
                if main_ws:
                    workspace_id = main_ws.id
                    studios = await document_manager.find_part_studios(doc.id, main_ws.id)
                    if studios:
                        part_studio_id = studios[0].id
                        part_studio_name = studios[0].name
            except Exception:  # noqa: BLE001
                logger.exception(
                    "create_document: post-create workspace/elementId resolution failed"
                )

            payload: Dict[str, Any] = {
                "ok": True,
                "document_id": doc.id,
                "document_name": doc.name,
                "workspace_id": workspace_id,
                "part_studio_id": part_studio_id,
                "part_studio_name": part_studio_name,
                "tool": "create_document",
            }
            return [TextContent(type="text", text=json.dumps(payload))]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error creating document: {e.response.status_code}")
            return [
                TextContent(
                    type="text",
                    text=f"Error creating document: API returned {e.response.status_code}: {e}",
                )
            ]
        except Exception as e:
            logger.exception("Unexpected error creating document")
            return [
                TextContent(
                    type="text",
                    text=f"Error creating document: {str(e)}",
                )
            ]

    elif name == "delete_document":
        try:
            await document_manager.delete_document(arguments["documentId"])
            payload = {
                "ok": True,
                "status": "OK",
                "document_id": arguments["documentId"],
                "error_message": None,
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            status_code = e.response.status_code
            logger.error(f"API error deleting document: {status_code}")
            return [TextContent(type="text", text=json.dumps({
                "ok": False,
                "status": "EXCEPTION",
                "document_id": arguments["documentId"],
                "error_message": f"HTTP {status_code}: {e}",
                "tool": name,
            }, indent=2))]
        except Exception as e:
            logger.exception("Unexpected error deleting document")
            return [TextContent(type="text", text=json.dumps({
                "ok": False,
                "status": "EXCEPTION",
                "document_id": arguments["documentId"],
                "error_message": str(e),
                "tool": name,
            }, indent=2))]

    elif name == "create_part_studio":
        try:
            result = await partstudio_manager.create_part_studio(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                name=arguments["name"],
            )
            element_id = result.get("id", "unknown")

            # Enumerate every PartStudio now in the workspace and report
            # those OTHER than the one we just created. Most new Onshape
            # documents ship with an empty default "Part Studio 1"; a caller
            # that later uses find_part_studios or get_elements can pick the
            # empty default by accident and render nothing. Returning the
            # list up-front lets the caller either target the new id we
            # surface or clean up the default explicitly.
            other_part_studios: list[dict[str, str]] = []
            try:
                elements = await document_manager.find_part_studios(
                    arguments["documentId"], arguments["workspaceId"],
                )
                other_part_studios = [
                    {"id": e.id, "name": e.name}
                    for e in elements
                    if e.id and e.id != element_id
                ]
            except Exception as enum_err:  # noqa: BLE001
                logger.warning(
                    f"create_part_studio: failed to enumerate siblings: {enum_err}"
                )

            payload = {
                "ok": True,
                "status": "OK",
                "element_id": element_id,
                "element_name": arguments["name"],
                "other_part_studios": other_part_studios,
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            logger.error(f"API error creating Part Studio: {e.response.status_code}")
            return [TextContent(type="text", text=json.dumps({
                "ok": False,
                "status": "EXCEPTION",
                "element_id": "",
                "element_name": arguments.get("name", ""),
                "other_part_studios": [],
                "error_message": f"HTTP {e.response.status_code}: {e}",
                "tool": name,
            }, indent=2))]
        except Exception as e:
            logger.exception("Unexpected error creating Part Studio")
            return [TextContent(type="text", text=json.dumps({
                "ok": False,
                "status": "EXCEPTION",
                "element_id": "",
                "element_name": arguments.get("name", ""),
                "other_part_studios": [],
                "error_message": str(e),
                "tool": name,
            }, indent=2))]

    elif name == "create_assembly":
        try:
            result = await assembly_manager.create_assembly(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                name=arguments["name"],
            )
            element_id = result.get("id", "")
            payload = {
                "ok": bool(element_id),
                "status": "OK" if element_id else "UNKNOWN",
                "element_id": element_id,
                "element_name": arguments["name"],
                "error_message": None if element_id else "API did not return an element id",
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating assembly")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "add_assembly_instance":
        try:
            # add_instance returns {} (Onshape quirk). Diff the instance list
            # pre/post to surface the new instance id so the caller doesn't
            # have to follow up with get_assembly.
            doc_id = arguments["documentId"]
            ws_id = arguments["workspaceId"]
            asm_eid = arguments["elementId"]
            before = await assembly_manager.get_assembly_definition(doc_id, ws_id, asm_eid)
            before_ids = {
                i.get("id") for i in before.get("rootAssembly", {}).get("instances", [])
            }
            await assembly_manager.add_instance(
                document_id=doc_id,
                workspace_id=ws_id,
                element_id=asm_eid,
                part_studio_element_id=arguments["partStudioElementId"],
                part_id=arguments.get("partId"),
                is_assembly=arguments.get("isAssembly", False),
            )
            after = await assembly_manager.get_assembly_definition(doc_id, ws_id, asm_eid)
            after_instances = after.get("rootAssembly", {}).get("instances", [])
            new_instances = [i for i in after_instances if i.get("id") not in before_ids]
            if new_instances:
                new_inst = new_instances[-1]
                instance_id = new_inst.get("id", "")
                instance_name = new_inst.get("name", "")
            else:
                instance_id, instance_name = "", ""
            payload = {
                "ok": bool(instance_id),
                "status": "OK" if instance_id else "UNKNOWN",
                "instance_id": instance_id,
                "instance_name": instance_name,
                "error_message": None if instance_id else "Could not diff-identify the new instance",
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error adding instance")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name in ("test_variable", "set_part_properties", "delete_instance",
                  "add_assembly_instances", "check_part_studio", "create_mate_relation",
                  "create_mate_group", "get_mate_values", "move_mates", "check_motion",
                  "get_assembly_report", "find_library_parts", "create_mirror", "get_api_usage", "set_api_balance",
                  "find_cots", "set_part_colors", "read_component", "plan_transmission",
                  "check_assembly_interference", "check_plan", "plan_hardware", "use_template"):
        try:
            payload = {"ok": True, "tool": name}
            where = tuple(arguments.get(k) for k in ("documentId", "workspaceId", "elementId"))
            if name in ("create_mate_relation", "create_mate_group", "create_mirror"):
                if name == "create_mate_relation":
                    options = {"ratio": "ratio", "distancePerTurn": "distance_per_turn",
                               "reverse": "reverse", "name": "name"}
                    result = await create_relation(
                        client, where, arguments["type"], arguments["mates"],
                        **{v: arguments[k] for k, v in options.items() if k in arguments})
                elif name == "create_mate_group":
                    result = await apply_assembly_feature_and_check(
                        client, *where, build_mate_group(arguments["instanceIds"], arguments.get("name") or "Group"))
                else:
                    plane = arguments["plane"]
                    if plane in ("Front", "Top", "Right"):
                        plane = await partstudio_manager.get_plane_id(*where, plane)
                    else:
                        plane = await _resolve_face_id(arguments, plane)
                    result = await apply_feature_and_check(
                        client, *where,
                        build_mirror(plane, body_ids=arguments.get("bodyIds"),
                                     feature_ids=arguments.get("featureIds"),
                                     operation=arguments.get("operationType", "NEW"),
                                     name=arguments.get("name") or "Mirror"),
                        track_changes=bool(arguments.get("trackChanges", False)))
                return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
            if name == "get_mate_values":
                payload["mates"] = values_for_reading(await MateDriver(client, where).read())
            elif name in ("move_mates", "check_motion"):
                check, images = name == "check_motion", []

                async def picture(row: dict) -> None:
                    try:
                        for v in await shaded_view_manager.render_assembly_views(*where, views=[arguments["view"]]):
                            row["image_id"] = v.image_id
                            images.append(ImageContent(type="image", mimeType="image/png",
                                                       data=base64.b64encode(get_image(v.image_id)).decode("ascii")))
                    except Exception as e:  # noqa: BLE001  the move itself is still good
                        row["image_error"] = str(e)

                payload.update(await run_positions(
                    client, where, arguments["positions"] if check else [arguments["position"]],
                    check=check, tolerance_mm=arguments.get("toleranceMm", 0.1),
                    overlaps=arguments.get("overlaps", True), picture=picture if arguments.get("view") else None))
                payload["ok"] = "not_restored" not in payload and not any("error" in r for r in payload["results"])
                return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str)), *images]
            elif name == "check_assembly_interference":
                payload.update(await check_collisions(
                    MeshStore(client, *where[:2]), await assembly_manager.get_assembly_definition(*where),
                    only=arguments.get("instanceIds")))
            elif name == "check_plan":
                payload.update(await _plan_check(arguments, where))
            elif name == "use_template":
                if arguments.get("template") and arguments.get("register"):
                    payload.update(await _register_template(client, arguments["template"], arguments))
                elif not arguments.get("template"):
                    payload["templates"] = {k: {"note": v["note"], "measures": {n: m["value"] for n, m in v["measures"].items()}}
                                            for k, v in templates().items()}
                else:
                    plan = plan_template(arguments["template"], arguments.get("measures") or {}, bool(arguments.get("elementId")))
                    key = json.dumps({k: v for k, v in arguments.items() if k not in ("create", "elementId")}, sort_keys=True)
                    payload.update(created=False, plan=plan)
                    if arguments.get("create") and key in _SHOWN_TEMPLATES:
                        target = (arguments["documentId"], arguments["workspaceId"])
                        done = await _use_template(client, target, plan, arguments.get("elementId"))
                        payload.update(done, created="elementId" in done)
                    else:
                        _SHOWN_TEMPLATES.add(key)
                        if arguments.get("create"):
                            payload["note"] = "nothing was created: there was no plan with this input in this session. Show this one first."
            elif name == "plan_hardware":
                with remembering("read" if arguments.get("readMissing") else "only") as recall:
                    try:
                        payload.update(await plan_hardware(
                            MeshStore(client, *where[:2]), await assembly_manager.get_assembly_definition(*where), arguments))
                        payload["assembly_read_on"] = min(recall.dates) if recall.dates else None
                    except NotRemembered:
                        payload["not_remembered"] = {"assembly": "1 call, and then 1 for each Part Studio in it: pass readMissing"}
            elif name == "get_assembly_report":
                payload.update(await assembly_report(client, where))
            elif name == "find_library_parts":
                payload.update(await _find_library_parts(
                    client, arguments["documentId"], arguments.get("query", ""),
                    arguments.get("versionId"), arguments.get("elementId")))
            elif name == "find_cots":
                payload.update(await _find_cots(arguments["query"]))
            elif name == "read_component":
                payload.update(await _read_component(client, arguments))
            elif name == "plan_transmission":
                payload.update(plan_transmission(arguments))
            elif name == "set_part_colors":
                payload.update(await _set_part_colors(
                    client, {k: arguments[k] for k in ("documentId", "workspaceId", "elementId")}, arguments["colors"]))
            elif name == "set_api_balance":
                payload["balance"] = set_balance(
                    arguments.get("used"), arguments.get("limit"), arguments.get("renewsOn"), arguments.get("plan"),
                    arguments.get("planCalls"), bool(arguments.get("endPlan")))
            elif name == "get_api_usage":
                payload.update(usage_summary(), api="ligada" if api_enabled() else API_OFF,
                               sent_this_run=client.sent, limit_this_run=api_budget())
            elif name == "test_variable":
                payload.update(await _test_variable(
                    client, arguments["documentId"], arguments["workspaceId"],
                    arguments["variableStudioId"], arguments["elementId"],
                    arguments["name"], arguments["values"],
                ))
            elif name == "set_part_properties":
                payload.update(await _set_part_properties(
                    client, arguments,
                    name=arguments.get("name"), material_from=arguments.get("materialFrom"),
                ))
            elif name == "add_assembly_instances":
                payload["instances"] = await _add_instances(
                    assembly_manager, arguments["documentId"], arguments["workspaceId"],
                    arguments["elementId"], arguments["instances"],
                )
            elif name == "check_part_studio":
                where = (arguments["documentId"], arguments["workspaceId"], arguments["elementId"])
                payload.update(await _check_part_studio(client, *where, arguments.get("expectedParts")))
                images = await _measures_and_image(payload, where)
                return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str)), *images]
            elif bool(arguments.get("instanceId")) == bool(arguments.get("instanceIds")):
                raise ValueError("pass either instanceId or instanceIds")
            elif arguments.get("instanceIds"):
                await assembly_manager.delete_instances(*where, arguments["instanceIds"])
                payload["instance_ids"] = arguments["instanceIds"]
            else:
                await assembly_manager.delete_instance(*where, arguments["instanceId"])
                payload["instance_id"] = arguments["instanceId"]
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception(f"{name} failed")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "transform_instance":
        try:
            transform = build_transform_matrix(
                tx=arguments.get("translateX", 0),
                ty=arguments.get("translateY", 0),
                tz=arguments.get("translateZ", 0),
                rx=arguments.get("rotateX", 0),
                ry=arguments.get("rotateY", 0),
                rz=arguments.get("rotateZ", 0),
            )
            occurrences = [{"path": [arguments["instanceId"]], "transform": transform}]
            await assembly_manager.transform_occurrences(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                occurrences=occurrences,
            )
            payload = {
                "ok": True,
                "status": "OK",
                "instance_id": arguments["instanceId"],
                "error_message": None,
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error transforming instance")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name in _MATE_TOOLS:
        try:
            mate_result = await _create_mate(client, arguments, _MATE_TOOLS[name])
            return [TextContent(type="text", text=_feature_apply_json(mate_result, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception(f"{name} failed")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_mate_connector":
        try:
            mc = MateConnectorBuilder(
                name=arguments.get("name", "Mate connector"),
                face_id=arguments["faceId"],
                occurrence_path=[arguments["instanceId"]],
            )
            if arguments.get("flipPrimary"):
                mc.set_flip_primary(True)
            secondary = arguments.get("secondaryAxisType")
            if secondary and secondary != "PLUS_X":
                mc.set_secondary_axis(secondary)
            ox = arguments.get("offsetX", 0)
            oy = arguments.get("offsetY", 0)
            oz = arguments.get("offsetZ", 0)
            if ox != 0 or oy != 0 or oz != 0:
                mc.set_translation(ox, oy, oz)
            mc_result = await apply_assembly_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                mc.build(),
            )
            return [TextContent(type="text", text=_feature_apply_json(mc_result, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating mate connector")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_sketch_circle":
        try:
            plane_id, plane, warnings = await _resolve_sketch_plane_id(arguments)
            sketch = SketchBuilder(name=arguments.get("name", "Sketch"), plane=plane, plane_id=plane_id)
            # Accept either center=[x,y] (matches create_sketch_rectangle's
            # array-of-numbers convention) or centerX/centerY (legacy schema).
            # LLMs reliably mix these up when calling blind; support both.
            if "center" in arguments and arguments["center"] is not None:
                cx, cy = arguments["center"][0], arguments["center"][1]
            else:
                cx = arguments.get("centerX", 0)
                cy = arguments.get("centerY", 0)
            var_center_arg = arguments.get("variableCenter")
            var_center = (
                (var_center_arg[0], var_center_arg[1])
                if isinstance(var_center_arg, (list, tuple)) and len(var_center_arg) == 2
                else None
            )
            sketch.add_circle(
                center=(cx, cy),
                radius=arguments["radius"],
                variable_radius=arguments.get("variableRadius"),
                variable_center=var_center,
            )
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                sketch.build(),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name, warnings=warnings))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating sketch circle")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_sketch_line":
        try:
            plane_id, plane, warnings = await _resolve_sketch_plane_id(arguments)
            sketch = SketchBuilder(name=arguments.get("name", "Sketch"), plane=plane, plane_id=plane_id)
            sketch.add_line(
                start=tuple(arguments["startPoint"]),
                end=tuple(arguments["endPoint"]),
            )
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                sketch.build(),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name, warnings=warnings))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating sketch line")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_sketch_arc":
        try:
            plane_id, plane, warnings = await _resolve_sketch_plane_id(arguments)
            sketch = SketchBuilder(name=arguments.get("name", "Sketch"), plane=plane, plane_id=plane_id)
            # Accept center=[x,y] (preferred, matches rectangle) or legacy centerX/centerY.
            if "center" in arguments and arguments["center"] is not None:
                cx, cy = arguments["center"][0], arguments["center"][1]
            else:
                cx = arguments.get("centerX", 0)
                cy = arguments.get("centerY", 0)
            var_center_arg = arguments.get("variableCenter")
            var_center = (
                (var_center_arg[0], var_center_arg[1])
                if isinstance(var_center_arg, (list, tuple)) and len(var_center_arg) == 2
                else None
            )
            sketch.add_arc(
                center=(cx, cy),
                radius=arguments["radius"],
                start_angle=arguments.get("startAngle", 0),
                end_angle=arguments.get("endAngle", 180),
                variable_radius=arguments.get("variableRadius"),
                variable_center=var_center,
            )
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                sketch.build(),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name, warnings=warnings))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating sketch arc")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_sketch":
        try:
            plane_id, plane, warnings = await _resolve_sketch_plane_id(arguments)
            sketch = SketchBuilder(
                name=arguments.get("name", "Sketch"), plane=plane, plane_id=plane_id
            )

            entities = list(arguments.get("entities") or [])
            constraints = list(arguments.get("constraints") or [])
            for key, expand in (("plate", expand_plate), ("tube", expand_tube)):
                if arguments.get(key):
                    new_entities, new_constraints = expand(arguments[key])
                    entities += new_entities
                    constraints += new_constraints
            if not entities:
                raise ValueError("pass `entities`, `plate` and/or `tube`")

            for i, ent in enumerate(entities):
                if not isinstance(ent, dict):
                    raise ValueError(f"entities[{i}] must be an object, got {type(ent).__name__}")
                # Constraint-first path: if the entity carries an `id`, it's
                # the new spec shape and goes through the constraint-aware
                # serializer (single-entity circles/arcs, user-supplied ids).
                if ent.get("id"):
                    sketch.add_entity_spec(ent)
                    continue
                etype = (ent.get("type") or "").lower()
                if etype == "rectangle":
                    sketch.add_rectangle(
                        corner1=tuple(ent["corner1"]),
                        corner2=tuple(ent["corner2"]),
                        variable_width=ent.get("variableWidth"),
                        variable_height=ent.get("variableHeight"),
                    )
                elif etype == "rounded_rectangle":
                    sketch.add_rounded_rectangle(
                        corner1=tuple(ent["corner1"]),
                        corner2=tuple(ent["corner2"]),
                        corner_radius=ent["cornerRadius"],
                    )
                elif etype == "circle":
                    var_center = ent.get("variableCenter")
                    var_center_tuple = (
                        (var_center[0], var_center[1])
                        if isinstance(var_center, (list, tuple)) and len(var_center) == 2
                        else None
                    )
                    sketch.add_circle(
                        center=tuple(ent["center"]),
                        radius=ent["radius"],
                        variable_radius=ent.get("variableRadius"),
                        variable_center=var_center_tuple,
                    )
                elif etype == "line":
                    sketch.add_line(
                        start=tuple(ent["start"]),
                        end=tuple(ent["end"]),
                    )
                elif etype == "arc":
                    var_center = ent.get("variableCenter")
                    var_center_tuple = (
                        (var_center[0], var_center[1])
                        if isinstance(var_center, (list, tuple)) and len(var_center) == 2
                        else None
                    )
                    sketch.add_arc(
                        center=tuple(ent["center"]),
                        radius=ent["radius"],
                        start_angle=ent.get("startAngle", 0),
                        end_angle=ent.get("endAngle", 180),
                        variable_radius=ent.get("variableRadius"),
                        variable_center=var_center_tuple,
                    )
                else:
                    raise ValueError(
                        f"entities[{i}].type must be rectangle | rounded_rectangle | circle | line | arc, "
                        f"got {ent.get('type')!r}"
                    )

            # Top-level constraints array — constraint-first surface.
            for i, cspec in enumerate(constraints):
                if not isinstance(cspec, dict):
                    raise ValueError(
                        f"constraints[{i}] must be an object, got {type(cspec).__name__}"
                    )
                sketch.add_constraint_spec(cspec)

            result = await apply_feature_and_check(
                client,
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                sketch.build(),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name, warnings=warnings))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating multi-entity sketch")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "edit_sketch":
        try:
            from onshape_mcp.api.sketch_edit import edit_sketch as _edit_sketch
            result = await _edit_sketch(
                client,
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
                arguments["sketchFeatureId"],
                add_entities=arguments.get("addEntities") or [],
                add_constraints=arguments.get("addConstraints") or [],
                remove_ids=arguments.get("removeIds") or [],
            )
            apply = result.apply
            payload = {
                "ok": apply.ok,
                "status": apply.status,
                "feature_id": apply.feature_id,
                "feature_type": apply.feature_type,
                "feature_name": apply.feature_name,
                "error_message": apply.error_message,
                "rolled_back": apply.rolled_back,
                "added_entity_ids": result.added_entity_ids,
                "added_constraint_ids": result.added_constraint_ids,
                "removed_entity_ids": result.removed_entity_ids,
                "removed_constraint_ids": result.removed_constraint_ids,
                "cascaded_removals": dict(Counter(c.referenced for c in result.cascaded_removals)),
                "tool": "edit_sketch",
            }
            # Use the standard hint surface so enum-specific advice
            # (SKETCH_DIMENSION_MISSING_PARAMETER etc.) still fires on
            # this path.
            payload["hints"] = _hints_for_result(apply)
            return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error editing sketch")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "inspect_sketch":
        try:
            features_doc = await partstudio_manager.get_features(
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
            )
            summary = await _inspect_solved_sketch(features_doc, arguments)
            payload: dict = {
                "ok": True,
                "tool": name,
                "sketch": {
                    "name": summary["name"],
                    "feature_id": summary["feature_id"],
                    "status": summary["status"],
                },
                "text": summary["text"],
            }
            if arguments.get("includeRaw"):
                payload["raw"] = _find_sketch(
                    features_doc,
                    sketch_feature_id=arguments.get("sketchFeatureId"),
                    sketch_name=arguments.get("sketchName"),
                )
            return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error inspecting sketch")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "render_sketch":
        try:
            features_doc = await partstudio_manager.get_features(
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
            )
            summary = await _inspect_solved_sketch(features_doc, arguments)
            width = int(arguments.get("width", 1000))
            height = int(arguments.get("height", 800))
            png = _render_sketch_png(
                entities=summary["entities"],
                constraints=summary["constraints"],
                width=width,
                height=height,
                title=f'Sketch "{summary["name"]}" (status={summary["status"]})',
                show_labels=bool(arguments.get("showLabels", True)),
                show_constraints=bool(arguments.get("showConstraints", True)),
            )
            image_id = _put_image(
                png,
                {
                    "kind": "sketch",
                    "did": arguments["documentId"],
                    "wid": arguments["workspaceId"],
                    "eid": arguments["elementId"],
                    "sketch_feature_id": summary["feature_id"],
                    "sketch_name": summary["name"],
                    "width": width,
                    "height": height,
                },
            )
            header = TextContent(
                type="text",
                text=(
                    f'Rendered sketch "{summary["name"]}" '
                    f'({summary["feature_id"]}, status={summary["status"]}) '
                    f"with {len(summary['entities'])} entities and "
                    f"{len(summary['constraints'])} constraints. "
                    f"image_id={image_id} ({width}x{height}, {len(png)}B)."
                ),
            )
            image = ImageContent(
                type="image",
                data=base64.b64encode(png).decode("ascii"),
                mimeType="image/png",
            )
            return [header, image]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error rendering sketch")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "list_sketches":
        try:
            features_doc = await partstudio_manager.get_features(
                arguments["documentId"],
                arguments["workspaceId"],
                arguments["elementId"],
            )
            sketches = _list_sketches(features_doc)
            lines = [f"SKETCHES ({len(sketches)}):"]
            for s in sketches:
                lines.append(
                    f"  [{s['status']:5s}] {s['name']:30s} "
                    f"entities={s['entity_count']:3d} "
                    f"constraints={s['constraint_count']:3d}  "
                    f"id={s['feature_id']}"
                )
            payload = {
                "ok": True,
                "tool": name,
                "sketches": sketches,
                "text": "\n".join(lines) if sketches else "SKETCHES: none",
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error listing sketches")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_fillet":
        try:
            fillet = FilletBuilder(name=arguments.get("name", "Fillet"), radius=arguments["radius"])
            for edge_id in arguments["edgeIds"]:
                fillet.add_edge(edge_id)
            if arguments.get("variableRadius"):
                fillet.set_radius(arguments["radius"], variable_name=arguments["variableRadius"])
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                fillet.build(),
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating fillet")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_chamfer":
        try:
            chamfer_type = ChamferType[arguments.get("chamferType", "EQUAL_OFFSETS")]
            chamfer = ChamferBuilder(name=arguments.get("name", "Chamfer"), distance=arguments["distance"], chamfer_type=chamfer_type)
            for edge_id in arguments["edgeIds"]:
                chamfer.add_edge(edge_id)
            if arguments.get("variableDistance"):
                chamfer.set_distance(arguments["distance"], variable_name=arguments["variableDistance"])
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                chamfer.build(),
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except KeyError:
            return [TextContent(type="text", text=_exception_json(
                ValueError("Invalid chamferType; must be EQUAL_OFFSETS | TWO_OFFSETS | OFFSET_ANGLE"),
                tool_name=name,
            ))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating chamfer")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_shell":
        try:
            shell = ShellBuilder(
                name=arguments.get("name", "Shell"),
                thickness=arguments["thickness"],
                outward=bool(arguments.get("outward", False)),
            )
            for face_id in arguments["faceIds"]:
                shell.add_face(face_id)
            if arguments.get("variableThickness"):
                shell.set_thickness(
                    arguments["thickness"], variable_name=arguments["variableThickness"]
                )
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                shell.build(),
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating shell")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_offset_plane":
        try:
            plane_name = arguments.get("plane")
            face_id = arguments.get("referenceFaceId")
            if bool(plane_name) == bool(face_id):
                return [TextContent(type="text", text=_exception_json(
                    ValueError("Pass exactly one of `plane` or `referenceFaceId`"),
                    tool_name=name,
                ))]
            if plane_name:
                reference_id = await partstudio_manager.get_plane_id(
                    arguments["documentId"], arguments["workspaceId"],
                    arguments["elementId"], plane_name,
                )
            else:
                reference_id = await _resolve_face_id(arguments, face_id)
            builder = OffsetPlaneBuilder(
                name=arguments.get("name", "Offset Plane"),
                reference_id=reference_id,
                offset=arguments["offset"],
                flip=bool(arguments.get("flip", False)),
            )
            if arguments.get("variableOffset"):
                builder.set_offset(
                    arguments["offset"], variable_name=arguments["variableOffset"]
                )
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                builder.build(),
                track_changes=False,  # construction planes don't change bodies
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating offset plane")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_revolve":
        try:
            op_type = RevolveType[arguments.get("operationType", "NEW")]
            revolve = RevolveBuilder(
                name=arguments.get("name", "Revolve"),
                sketch_feature_id=arguments["sketchFeatureId"],
                axis=arguments.get("axis", "Y"),
                angle=arguments.get("angle", 360.0),
                operation_type=op_type,
            )
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                revolve.build(),
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except KeyError:
            return [TextContent(type="text", text=_exception_json(
                ValueError("Invalid operationType; must be NEW | ADD | REMOVE | INTERSECT"),
                tool_name=name,
            ))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating revolve")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_linear_pattern":
        try:
            pattern = LinearPatternBuilder(
                name=arguments.get("name", "Linear pattern"),
                distance=arguments["distance"],
                count=arguments.get("count", 2),
                direction_edge_id=arguments["directionEdgeId"],
            )
            for fid in arguments["featureIds"]:
                pattern.add_feature(fid)
            # Legacy `direction` axis still accepted but ignored in favor of the
            # real edge reference; pattern.set_direction is a no-op at build time
            # once direction_edge_id is set.
            if arguments.get("direction"):
                pattern.set_direction(arguments["direction"])
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                pattern.build(),
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating linear pattern")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_circular_pattern":
        try:
            pattern = CircularPatternBuilder(
                name=arguments.get("name", "Circular pattern"),
                count=arguments["count"],
            )
            pattern.set_angle(arguments.get("angle", 360.0))
            pattern.set_axis(arguments["axisEntityId"])
            for fid in arguments["featureIds"]:
                pattern.add_feature(fid)
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                pattern.build(),
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating circular pattern")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "create_boolean":
        try:
            bool_type = BooleanType[arguments["booleanType"]]
            boolean = BooleanBuilder(name=arguments.get("name", "Boolean"), boolean_type=bool_type)
            for body_id in arguments["toolBodyIds"]:
                boolean.add_tool_body(body_id)
            for body_id in arguments.get("targetBodyIds", []):
                boolean.add_target_body(body_id)
            result = await apply_feature_and_check(
                client,
                arguments["documentId"], arguments["workspaceId"], arguments["elementId"],
                boolean.build(),
                track_changes=bool(arguments.get("trackChanges", False)),
            )
            return [TextContent(type="text", text=_feature_apply_json(result, tool_name=name))]
        except KeyError:
            return [TextContent(type="text", text=_exception_json(
                ValueError("Invalid booleanType; must be UNION | SUBTRACT | INTERSECT"),
                tool_name=name,
            ))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error creating boolean")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "eval_featurescript":
        try:
            result = await featurescript_manager.evaluate(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                script=arguments["script"],
            )
            # Surface parser/runtime notices upfront. The full result tree
            # (BTFSValueMap-wrapped) is the primary payload but notices live
            # at the top of the response and were getting visually buried
            # mid-debug -- per the agent-SDK FS-frontier transcripts the
            # actual diagnostic was already on the wire and just being
            # ignored. See fs_notices.format_notices.
            from onshape_mcp.api.fs_notices import format_notices
            notices = result.get("notices") if isinstance(result, dict) else None
            value = _unwrap_fsvalue(result.get("result"))
            shown = value if isinstance(value, str) else json.dumps(value, default=str)
            if result.get("console"):
                shown += f"\nconsole: {result['console']}"
            prefix = ""
            if notices:
                rendered = format_notices(notices)
                if rendered:
                    prefix = f"NOTICES ({len(notices)}):\n{rendered}\n\n"
            return [TextContent(
                type="text",
                text=f"{prefix}FeatureScript result (lengths in meters, angles in radians):\n{shown}",
            )]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error evaluating FeatureScript: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            return [TextContent(type="text", text=f"Error evaluating FeatureScript: {str(e)}")]

    elif name == "get_bounding_box":
        try:
            result = await featurescript_manager.get_bounding_box(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
            )
            return [TextContent(type="text", text=f"Bounding box:\n{json.dumps(result, indent=2)}")]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error getting bounding box: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            return [TextContent(type="text", text=f"Error getting bounding box: {str(e)}")]

    elif name == "export_part_studio":
        try:
            result = await export_manager.export_part_studio_and_download(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                format_name=arguments.get("format", "STL"),
                part_id=arguments.get("partId"),
                timeout_seconds=float(arguments.get("timeoutSeconds", 120)),
                poll_interval_seconds=float(arguments.get("pollIntervalSeconds", 1.0)),
            )
            return [
                TextContent(
                    type="text",
                    text=_format_export_result(result, arguments["elementId"]),
                )
            ]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error exporting: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            logger.exception("Unexpected error exporting Part Studio")
            return [TextContent(type="text", text=f"Error exporting: {str(e)}")]

    elif name == "export_assembly":
        try:
            result = await export_manager.export_assembly_and_download(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                format_name=arguments.get("format", "STL"),
                timeout_seconds=float(arguments.get("timeoutSeconds", 120)),
                poll_interval_seconds=float(arguments.get("pollIntervalSeconds", 1.0)),
            )
            return [
                TextContent(
                    type="text",
                    text=_format_export_result(result, arguments["elementId"]),
                )
            ]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error exporting: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            logger.exception("Unexpected error exporting Assembly")
            return [TextContent(type="text", text=f"Error exporting: {str(e)}")]

    elif name == "get_assembly_positions":
        try:
            report = await get_assembly_positions(
                assembly_manager=assembly_manager,
                partstudio_manager=partstudio_manager,
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
            )
            return [TextContent(type="text", text=report)]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error getting positions: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            return [TextContent(type="text", text=f"Error getting positions: {str(e)}")]

    elif name == "set_instance_position":
        try:
            msg, (x_mm, y_mm, z_mm) = await set_absolute_position(
                assembly_manager=assembly_manager,
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                instance_id=arguments["instanceId"],
                x=arguments["x"],
                y=arguments["y"],
                z=arguments["z"],
            )
            payload = {
                "ok": True,
                "status": "OK",
                "instance_id": arguments["instanceId"],
                "position_mm": {"x": x_mm, "y": y_mm, "z": z_mm},
                "message": msg,
                "error_message": None,
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("Unexpected error setting instance position")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "align_instance_to_face":
        try:
            msg = await align_to_face(
                assembly_manager=assembly_manager,
                partstudio_manager=partstudio_manager,
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                source_instance_id=arguments["sourceInstanceId"],
                target_instance_id=arguments["targetInstanceId"],
                face=arguments["face"],
            )
            payload = {
                "ok": True,
                "status": "OK",
                "source_instance_id": arguments["sourceInstanceId"],
                "target_instance_id": arguments["targetInstanceId"],
                "face": arguments["face"],
                "message": msg,
                "error_message": None,
                "tool": name,
            }
            return [TextContent(type="text", text=json.dumps(payload, indent=2))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except ValueError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]
        except Exception as e:
            logger.exception("Unexpected error aligning instance")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "get_body_details":
        try:
            result = await partstudio_manager.get_body_details(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
            )

            bodies = result.get("bodies", [])
            if not bodies:
                return [TextContent(type="text", text="No bodies found in Part Studio.")]

            output_parts = []
            for body in bodies:
                body_id = body.get("id", "N/A")
                body_type = body.get("type", "N/A")

                faces = body.get("faces", [])

                # Collect planar face data for enrichment
                planar_data = []
                for face in faces:
                    surface = face.get("surface", {})
                    if surface.get("type", "").lower() == "plane":
                        normal = surface.get("normal", {})
                        origin = surface.get("origin", {})
                        planar_data.append({
                            "id": face.get("id", "N/A"),
                            "nx": normal.get("x", 0),
                            "ny": normal.get("y", 0),
                            "nz": normal.get("z", 0),
                            "ox": origin.get("x", 0),
                            "oy": origin.get("y", 0),
                            "oz": origin.get("z", 0),
                        })

                enriched = _enrich_rectangular_body(planar_data)

                if enriched:
                    dims = enriched["dimensions"]
                    part_header = f"**Body: {body_id}** (type: {body_type})"
                    part_header += f"\n  Bounding box: {dims[0]:.3f}\" x {dims[1]:.3f}\" x {dims[2]:.3f}\" (X x Y x Z)"

                    faces_info = []
                    for face in faces:
                        face_id = face.get("id", "N/A")
                        surface = face.get("surface", {})
                        surface_type = surface.get("type", "unknown")

                        if face_id in enriched["faces"]:
                            ef = enriched["faces"][face_id]
                            face_line = f"  Face `{face_id}`: {surface_type}"
                            face_line += f" | {ef['label']} face"
                            face_line += f" | {ef['width']:.2f}\" x {ef['height']:.2f}\""
                            face_line += f" | outward normal={ef['outward_normal']}"
                        else:
                            face_line = f"  Face `{face_id}`: {surface_type}"

                        faces_info.append(face_line)

                    faces_info.append("")
                    faces_info.append(
                        "  MC axes: Z=outward normal, X=world+X (for Y/Z faces). "
                        "offsetZ>0 moves AWAY from body, <0 moves INTO body."
                    )

                    output_parts.append(part_header + "\n" + "\n".join(faces_info))
                else:
                    # Fallback to original format for non-rectangular bodies
                    part_header = f"**Body: {body_id}** (type: {body_type})"
                    faces_info = []
                    for face in faces:
                        face_id = face.get("id", "N/A")
                        surface = face.get("surface", {})
                        surface_type = surface.get("type", "unknown")
                        face_line = f"  Face `{face_id}`: {surface_type}"
                        stype_lower = surface_type.lower()
                        if stype_lower == "plane":
                            normal = surface.get("normal", {})
                            origin = surface.get("origin", {})
                            nx = normal.get("x", 0)
                            ny = normal.get("y", 0)
                            nz = normal.get("z", 0)
                            ox = origin.get("x", 0)
                            oy = origin.get("y", 0)
                            oz = origin.get("z", 0)
                            face_line += f" | normal=({nx:.4f}, {ny:.4f}, {nz:.4f})"
                            face_line += f" | origin=({ox:.6f}, {oy:.6f}, {oz:.6f})m"
                        elif stype_lower == "cylinder":
                            radius = surface.get("radius", 0)
                            face_line += f" | radius={radius:.6f}m"
                        faces_info.append(face_line)
                    output_parts.append(part_header + "\n" + "\n".join(faces_info))

            return [
                TextContent(
                    type="text",
                    text=f"Body Details ({len(bodies)} bodies):\n\n" + "\n\n".join(output_parts),
                )
            ]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error getting body details: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            return [TextContent(type="text", text=f"Error getting body details: {str(e)}")]

    elif name == "get_assembly_features":
        try:
            result = await assembly_manager.get_features(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
            )

            features = result.get("features", [])
            feature_states = result.get("featureStates", {})

            if not features:
                return [TextContent(type="text", text="No features found in assembly.")]

            feature_lines = []
            for i, feat in enumerate(features, 1):
                feat_type = feat.get("typeName", feat.get("btType", "unknown"))
                feat_id = feat.get("featureId", "N/A")
                feat_name = feat.get("name", "Unnamed")
                state_info = feature_states.get(feat_id, {})
                state = state_info.get("featureStatus", "UNKNOWN")

                line = f"{i}. **{feat_name}** ({feat_type})"
                line += f"\n   ID: `{feat_id}` | State: {state}"

                # For mates, show mate type
                if feat_type == "mate" or feat.get("btType") == "BTMMate-64":
                    params = feat.get("parameters", [])
                    for p in params:
                        if p.get("parameterId") == "mateType":
                            line += f" | Type: {p.get('value', 'N/A')}"
                            break
                    limits = [
                        f"{p['parameterId']}={p.get('expression') or p.get('value')}"
                        for p in params
                        if str(p.get("parameterId", "")).startswith("limit")
                    ]
                    if limits:
                        line += "\n   Limits: " + ", ".join(limits)

                if feat.get("btType") == "BTMMateGroup-65":
                    members = ["/".join(q.get("path") or []) for p in feat.get("parameters") or []
                               for q in p.get("queries") or []]
                    line += f"\n   Members ({len(members)}): " + ", ".join(members)

                feature_lines.append(line)

            return [
                TextContent(
                    type="text",
                    text=f"Assembly Features ({len(features)}):\n\n" + "\n\n".join(feature_lines),
                )
            ]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error getting assembly features: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            return [TextContent(type="text", text=f"Error getting assembly features: {str(e)}")]

    elif name == "get_face_coordinate_system":
        try:
            from .analysis.face_cs import query_face_coordinate_system

            cs = await query_face_coordinate_system(
                assembly_manager=assembly_manager,
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                instance_id=arguments["instanceId"],
                face_id=arguments["faceId"],
            )

            ox, oy, oz = cs.origin_inches
            zx, zy, zz = cs.z_axis
            xx, xy, xz = cs.x_axis
            yx, yy, yz = cs.y_axis

            text = (
                f"Face `{arguments['faceId']}` coordinate system on instance `{arguments['instanceId']}`:\n\n"
                f"  Origin: ({ox:.4f}, {oy:.4f}, {oz:.4f}) inches\n"
                f"  Z-axis (outward normal): ({zx:.6f}, {zy:.6f}, {zz:.6f})\n"
                f"  X-axis: ({xx:.6f}, {xy:.6f}, {xz:.6f})\n"
                f"  Y-axis: ({yx:.6f}, {yy:.6f}, {yz:.6f})"
            )
            return [TextContent(type="text", text=text)]
        except RuntimeError as e:
            return [TextContent(type="text", text=f"Error querying face CS: {str(e)}")]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"Error querying face CS: API returned {e.response.status_code}: {e}")]
        except Exception as e:
            return [TextContent(type="text", text=f"Error querying face CS: {str(e)}")]

    # === Visual / Rendering Tools (added by dyna-fork) ===
    elif name in ("render_part_studio_views", "render_assembly_views"):
        try:
            render_fn = (
                shaded_view_manager.render_part_studio_views
                if name == "render_part_studio_views"
                else shaded_view_manager.render_assembly_views
            )
            rendered = await render_fn(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                views=arguments.get("views") or None,
                width=int(arguments.get("width", 1200)),
                height=int(arguments.get("height", 800)),
                edges=bool(arguments.get("edges", True)),
            )
            out: list[TextContent | ImageContent] = [
                TextContent(
                    type="text",
                    text=(
                        f"Rendered {len(rendered)} view(s). image_ids can be passed to "
                        "crop_image. "
                        + ", ".join(
                            f"{r.view}={r.image_id} ({r.width}x{r.height}, {r.bytes}B)"
                            for r in rendered
                        )
                    ),
                )
            ]
            for r in rendered:
                png = get_image(r.image_id)
                out.append(
                    ImageContent(
                        type="image",
                        data=base64.b64encode(png).decode("ascii"),
                        mimeType="image/png",
                    )
                )
            return out
        except httpx.HTTPStatusError as e:
            body = ""
            try:
                body = e.response.text[:400]
            except Exception:
                pass
            return [
                TextContent(
                    type="text",
                    text=(
                        f"Render failed: HTTP {e.response.status_code} on /shadedviews. "
                        f"Body: {body}"
                    ),
                )
            ]
        except Exception as e:
            return [TextContent(type="text", text=f"Render failed: {e}")]

    elif name == "extract_drawing_dimensions":
        try:
            callouts = extract_callouts(arguments["imagePath"])
            payload = callouts_to_dict(callouts)
            n = len(callouts)
            by_kind = payload["by_kind"]
            summary_lines = [
                f"Extracted {n} numeric callouts from {arguments['imagePath']}.",
                "",
                "BY KIND (use these as the candidate dimensions for your build):",
            ]
            for kind in ("length", "radius", "diameter", "thread", "angle", "count", "scale"):
                vals = by_kind.get(kind, [])
                if vals:
                    summary_lines.append(f"  {kind}: {vals}")
            summary_lines.append("")
            summary_lines.append("FULL TABLE (text @ pixel-x,y, conf):")
            for c in callouts:
                summary_lines.append(
                    f"  [{c.kind:>9}] {c.text!r:<28} @ ({c.x},{c.y}) conf={c.confidence:.0f}"
                )
            return [TextContent(type="text", text="\n".join(summary_lines))]
        except FileNotFoundError as e:
            return [TextContent(type="text", text=f"extract_drawing_dimensions: {e}")]
        except Exception as e:
            logger.exception("extract_drawing_dimensions failed")
            return [TextContent(type="text", text=f"extract_drawing_dimensions failed: {e}")]

    elif name == "load_local_image":
        try:
            rv = load_local_image(arguments["imagePath"])
            png = get_image(rv.image_id)
            return [
                TextContent(
                    type="text",
                    text=(
                        f"Loaded {arguments['imagePath']} ({rv.width}x{rv.height}px, "
                        f"{rv.bytes} bytes). image_id={rv.image_id}. "
                        f"You can now crop_image on this id to zoom into callouts."
                    ),
                ),
                ImageContent(
                    type="image",
                    data=base64.b64encode(png).decode("ascii"),
                    mimeType="image/png",
                ),
            ]
        except FileNotFoundError as e:
            return [TextContent(type="text", text=f"load_local_image: {e}")]
        except Exception as e:
            logger.exception("load_local_image failed")
            return [TextContent(type="text", text=f"load_local_image failed: {e}")]

    elif name == "compare_to_reference":
        try:
            views = arguments.get("views") or ["iso", "top", "front", "right"]
            # Fetch bbox in parallel with the renders so the composite can
            # annotate the agent row with world-space dimensions (drawings
            # specify mm, composite visuals don't — without this the agent
            # can't tell a 200mm build from an 800mm build side-by-side).
            rendered_task = asyncio.create_task(
                shaded_view_manager.render_part_studio_views(
                    document_id=arguments["documentId"],
                    workspace_id=arguments["workspaceId"],
                    element_id=arguments["elementId"],
                    views=views,
                    width=int(arguments.get("width", 800)),
                    height=int(arguments.get("height", 600)),
                )
            )
            bbox_task = asyncio.create_task(
                featurescript_manager.get_bounding_box(
                    document_id=arguments["documentId"],
                    workspace_id=arguments["workspaceId"],
                    element_id=arguments["elementId"],
                )
            )
            rendered, bbox_raw = await asyncio.gather(
                rendered_task, bbox_task, return_exceptions=True,
            )
            if isinstance(rendered, Exception):
                raise rendered
            agent_bbox_mm = None
            if not isinstance(bbox_raw, Exception) and bbox_raw:
                try:
                    minp = bbox_raw.get("minCorner") or {}
                    maxp = bbox_raw.get("maxCorner") or {}
                    # Values are in meters; convert to mm for the label.
                    dx = (float(maxp.get("x", 0)) - float(minp.get("x", 0))) * 1000.0
                    dy = (float(maxp.get("y", 0)) - float(minp.get("y", 0))) * 1000.0
                    dz = (float(maxp.get("z", 0)) - float(minp.get("z", 0))) * 1000.0
                    agent_bbox_mm = (dx, dy, dz)
                except Exception:
                    agent_bbox_mm = None
            composite = compose_reference_comparison(
                reference_image_path=arguments["referenceImagePath"],
                rendered_views=rendered,
                agent_bbox_mm=agent_bbox_mm,
            )
            png = get_image(composite.image_id)
            return [
                TextContent(
                    type="text",
                    text=(
                        f"Comparison composite: reference `{arguments['referenceImagePath']}` "
                        f"on top, your build's {len(rendered)} views ({', '.join(views)}) on the "
                        f"bottom row. image_id={composite.image_id}, "
                        f"{composite.width}x{composite.height}px. Scan for: (a) features in the "
                        f"reference missing from your row, (b) your features in wrong positions "
                        f"relative to reference, (c) proportions that don't match."
                    ),
                ),
                ImageContent(
                    type="image",
                    data=base64.b64encode(png).decode("ascii"),
                    mimeType="image/png",
                ),
            ]
        except FileNotFoundError as e:
            return [TextContent(type="text", text=f"compare_to_reference: {e}")]
        except Exception as e:
            logger.exception("compare_to_reference failed")
            return [TextContent(type="text", text=f"compare_to_reference failed: {e}")]

    elif name == "crop_image":
        try:
            rv = crop_cached_image(
                image_id=arguments["imageId"],
                x1=arguments["x1"],
                y1=arguments["y1"],
                x2=arguments["x2"],
                y2=arguments["y2"],
            )
            png = get_image(rv.image_id)
            return [
                TextContent(
                    type="text",
                    text=(
                        f"Cropped {arguments['imageId']} to "
                        f"({arguments['x1']:.3f},{arguments['y1']:.3f})-"
                        f"({arguments['x2']:.3f},{arguments['y2']:.3f}): "
                        f"{rv.width}x{rv.height}px. New image_id: {rv.image_id}"
                    ),
                ),
                ImageContent(
                    type="image",
                    data=base64.b64encode(png).decode("ascii"),
                    mimeType="image/png",
                ),
            ]
        except KeyError:
            return [
                TextContent(
                    type="text",
                    text=f"crop_image: image_id '{arguments.get('imageId')}' not in cache. Call list_cached_images to see what's available.",
                )
            ]
        except ValueError as e:
            return [TextContent(type="text", text=f"crop_image: {e}")]
        except Exception as e:
            return [TextContent(type="text", text=f"crop_image failed: {e}")]

    elif name == "list_entities":
        try:
            result = await entity_manager.list_entities(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                kinds=arguments.get("kinds") or None,
                body_index=arguments.get("bodyIndex"),
                geometry_type=arguments.get("geometryType"),
                outward_axis=arguments.get("outwardAxis"),
                at_z_mm=arguments.get("atZmm"),
                at_z_tol_mm=arguments.get("atZtolMm", 0.5),
                radius_range_mm=arguments.get("radiusRangeMm"),
                length_range_mm=arguments.get("lengthRangeMm"),
            )
            return [TextContent(type="text", text=json.dumps(result, indent=2, default=str))]
        except ValueError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]
        except httpx.HTTPStatusError as e:
            return [
                TextContent(
                    type="text",
                    text=f"list_entities failed: HTTP {e.response.status_code} on /bodydetails.",
                )
            ]
        except Exception as e:
            return [TextContent(type="text", text=f"list_entities failed: {e}")]

    elif name == "describe_part_studio":
        try:
            snap = await describe_manager.describe_part_studio(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                views=arguments.get("views") or None,
                render_width=int(arguments.get("renderWidth", 1200)),
                render_height=int(arguments.get("renderHeight", 800)),
                include_faces=bool(arguments.get("includeFaces", False)),
            )
            out: list[TextContent | ImageContent] = [
                TextContent(type="text", text=snap.structured_text)
            ]
            for r in snap.views:
                png = get_image(r.image_id)
                out.append(
                    ImageContent(
                        type="image",
                        data=base64.b64encode(png).decode("ascii"),
                        mimeType="image/png",
                    )
                )
            return out
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"describe_part_studio failed: HTTP {e.response.status_code}.")]
        except Exception as e:
            logger.exception("describe_part_studio failed")
            return [TextContent(type="text", text=f"describe_part_studio failed: {e}")]

    elif name == "measure":
        try:
            result = await measurement_manager.measure(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                element_id=arguments["elementId"],
                entity_a_id=arguments["entityAId"],
                entity_b_id=arguments["entityBId"],
            )
            return [TextContent(type="text", text=json.dumps(result, indent=2, default=str))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"measure failed: HTTP {e.response.status_code}.")]
        except Exception as e:
            return [TextContent(type="text", text=f"measure failed: {e}")]

    elif name == "get_mass_properties":
        try:
            if arguments.get("partId"):
                result = await measurement_manager.mass_properties_part(
                    document_id=arguments["documentId"],
                    workspace_id=arguments["workspaceId"],
                    element_id=arguments["elementId"],
                    part_id=arguments["partId"],
                )
            else:
                result = await measurement_manager.mass_properties_part_studio(
                    document_id=arguments["documentId"],
                    workspace_id=arguments["workspaceId"],
                    element_id=arguments["elementId"],
                )
            return [TextContent(type="text", text=json.dumps(result, indent=2, default=str))]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=f"get_mass_properties failed: HTTP {e.response.status_code}.")]
        except Exception as e:
            return [TextContent(type="text", text=f"get_mass_properties failed: {e}")]

    elif name == "list_cached_images":
        entries = list_cached_image_ids()
        if not entries:
            return [TextContent(type="text", text="No images cached yet. Call render_part_studio_views or render_assembly_views first.")]
        lines = [f"{len(entries)} image(s) in cache:"]
        for e in entries:
            view = e.get("view", "?")
            src = e.get("source", {})
            dims = f"{e.get('width', '?')}x{e.get('height', '?')}"
            crop_of = e.get("crop_of")
            crop_note = f" (crop of {crop_of} bbox={e.get('crop_bbox')})" if crop_of else ""
            lines.append(
                f"  - {e['image_id']}: view={view} source={src.get('kind','?')}:{src.get('eid','?')} {dims} {e['bytes']}B{crop_note}"
            )
        return [TextContent(type="text", text="\n".join(lines))]

    elif name == "write_featurescript_feature":
        calls_before = client.sent
        try:
            out = await custom_feature_manager.apply_featurescript_feature(
                document_id=arguments["documentId"],
                workspace_id=arguments["workspaceId"],
                part_studio_element_id=arguments["elementId"],
                feature_type=arguments["featureType"],
                feature_script=arguments["featureScript"],
                feature_name=arguments["featureName"],
                parameters=arguments.get("parameters"),
                fs_element_name=arguments.get("fsElementName"),
                fs_element_id=arguments.get("fsElementId"),
                feature_id=arguments.get("featureId"),
            )
            apply = out["apply_result"]
            payload = {
                "ok": apply.ok,
                "status": apply.status,
                "feature_id": apply.feature_id,
                "feature_type": apply.feature_type,
                "feature_name": apply.feature_name,
                "error_message": apply.error_message,
                "fs_element_id": out["fs_element_id"],
                "source_microversion_id": out.get("source_microversion_id"),
                "tool": "write_featurescript_feature",
            }
            images = []
            if apply.ok and arguments.get("check", True):
                where = (arguments["documentId"], arguments["workspaceId"], arguments["elementId"])
                images = await _measures_and_image(payload, where)
            payload["calls_spent"] = client.sent - calls_before
            return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str)), *images]
        except httpx.HTTPStatusError as e:
            return [TextContent(type="text", text=_exception_json(e, tool_name=name, status_code=e.response.status_code))]
        except Exception as e:
            logger.exception("write_featurescript_feature failed")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name in _GENERATORS:
        calls_before = client.sent
        try:
            if name == "generate_set":
                _need_swerve(arguments)
            part = _GENERATORS[name](arguments)
            payload = {"tool": name, "ok": True, "plan": part["report"]}
            where = tuple(arguments.get(k) for k in ("documentId", "workspaceId", "elementId"))
            if any(where) and not all(where):
                raise ValueError("pass documentId, workspaceId and elementId together, or none for the plan only")
            images = [ImageContent(type="image", mimeType="image/png", data=base64.b64encode(part["png"]).decode("ascii"))]
            if all(where):
                steps = plate_steps(arguments["name"], part) if name == "generate_plate" else part["steps"]
                resume = dict(arguments.get("resume") or {})
                if arguments.get("layout"):
                    resume["layout"] = arguments["layout"].get("feature")
                    if not resume["layout"]:
                        raise ValueError("`layout` needs `feature`, the id of its sketch. Nothing was sent")
                images = await _create_features(payload, where, steps, resume, check=name != "generate_layout",
                                                later=5 * (name == "generate_set" or bool(arguments.get("assembly")))) or images
                if name == "generate_belts" and payload["ok"] and arguments.get("assembly"):
                    payload["features"].update(assembly=arguments["assembly"], group=None)
                    await _assemble(payload, where, arguments["name"], part["bodies"], [], int(arguments.get("existingParts") or 0), fix=False)
                if name == "generate_set" and payload["ok"]:
                    await _assemble(payload, where, arguments["name"], part["bodies"], part["components"], int(arguments.get("existingParts") or 0))
            payload["calls_spent"] = client.sent - calls_before
            return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str, ensure_ascii=False)), *images]
        except Exception as e:
            logger.exception("%s failed", name)
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "assemble_mechanism":
        try:
            where = tuple(arguments[k] for k in ("documentId", "workspaceId", "elementId"))
            key = json.dumps({k: v for k, v in arguments.items() if k not in ("create", "resume")}, sort_keys=True)
            with remembering("only"):
                try:
                    root = (await assembly_manager.get_assembly_definition(*where)).get("rootAssembly") or {}
                    existing = {i["id"] for i in root.get("instances") or []}
                except NotRemembered:
                    existing = None
            resume = arguments.get("resume")
            plan = plan_mechanism(arguments, None if resume else existing)
            payload, images = {"tool": name, "ok": True, "created": False, "plan": plan}, []
            if arguments.get("create") and (resume or key in _SHOWN_MECHANISMS):
                async def mate(spec: dict) -> FeatureApplyResult:
                    return await _create_mate(client, dict(zip(("documentId", "workspaceId", "elementId"), where), **spec), MateType[spec["type"]])

                async def picture(row: dict) -> None:
                    try:
                        for v in await shaded_view_manager.render_assembly_views(*where, views=[arguments["view"]]):
                            row["image_id"] = v.image_id
                            images.append(ImageContent(type="image", mimeType="image/png",
                                                       data=base64.b64encode(get_image(v.image_id)).decode("ascii")))
                    except Exception as e:  # noqa: BLE001  the assembly itself is still good
                        row["image_error"] = str(e)

                payload.update(created=True, **await assemble(client, where, arguments, plan, mate, picture))
            else:
                if existing is None:
                    plan["warnings"].append("A montagem não está na memória: ids e batidas não foram conferidos.")
                parts = [*(arguments.get("insert") or []), *(i for s in arguments.get("subassemblies") or [] for i in s["insert"])]
                if parts or arguments.get("screws") or arguments.get("move"):
                    payload["check"] = await _plan_check(
                        {**{k: arguments.get(k) for k in ("screws", "ignore", "move", "swerve")}, "insert": parts, "remove": arguments.get("delete")}, where)
                # what is inside the swerve never becomes a shown plan, so `create` cannot follow it
                inside = [o for o in (payload.get("check") or {}).get("overlaps", []) if f"{o['a']}|{o['b']}".find("swerve ") >= 0]
                if inside:
                    payload.update(ok=False, note="parts inside the swerve: this plan cannot be created. Move or resize them")
                else:
                    _SHOWN_MECHANISMS.add(key)
                    if arguments.get("create"):
                        payload["note"] = "nothing was created: there was no plan with this input in this session. Show this one first."
            return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str, ensure_ascii=False)), *images]
        except Exception as e:
            logger.exception("assemble_mechanism failed")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    elif name == "lighten_plate":
        calls_before = client.sent
        try:
            where = tuple(arguments[k] for k in ("documentId", "workspaceId", "elementId"))
            key = json.dumps({k: v for k, v in arguments.items() if k not in ("create", "reuse")}, sort_keys=True)
            last, plate = _READ_PLATES.pop(where, ("", None))
            planned = bool(arguments.get("create")) and last == key
            if plate is None or not (planned or arguments.get("reuse")):
                plate = await read_plate(client, *where)
            part = generate_relief(plate, arguments)
            payload = {"tool": name, "ok": True, "created": planned, "plan": part["report"]}
            images = [ImageContent(type="image", mimeType="image/png", data=base64.b64encode(part["png"]).decode("ascii"))]
            if planned:
                done = {"plate": plate["owner"]}
                images = await _create_features(payload, where, part["steps"], done) or images
                if payload["ok"]:
                    remember_holes(where[2], part["holes"])
            else:
                _READ_PLATES[where] = (key, plate)
                payload["changed_since_last_relief"] = changed_holes(where[2], part["holes"])
                if arguments.get("create"):
                    payload["note"] = "nothing was created: there was no plan with this input in this session. Show this one first."
            payload["calls_spent"] = client.sent - calls_before
            return [TextContent(type="text", text=json.dumps(payload, indent=2, default=str, ensure_ascii=False)), *images]
        except Exception as e:
            logger.exception("lighten_plate failed")
            return [TextContent(type="text", text=_exception_json(e, tool_name=name))]

    else:
        raise ValueError(f"Unknown tool: {name}")


async def main_stdio():
    """Run the MCP server with stdio transport."""
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


def create_sse_app():
    """Create SSE ASGI application."""
    from mcp.server.sse import SseServerTransport

    sse = SseServerTransport("/messages")

    async def app_logic(scope, receive, send):
        """Main ASGI app logic."""
        if scope["type"] == "http":
            path = scope["path"]

            if path == "/sse":
                # Handle SSE endpoint
                async with sse.connect_sse(scope, receive, send) as streams:
                    await app.run(streams[0], streams[1], app.create_initialization_options())
            elif path == "/messages" and scope["method"] == "POST":
                # Handle POST messages endpoint
                await sse.handle_post_message(scope, receive, send)
            else:
                # 404 for other paths
                await send(
                    {
                        "type": "http.response.start",
                        "status": 404,
                        "headers": [[b"content-type", b"text/plain"]],
                    }
                )
                await send(
                    {
                        "type": "http.response.body",
                        "body": b"Not Found",
                    }
                )

    return app_logic


# Create module-level SSE app for uvicorn reload
sse_app = create_sse_app()


def main():
    """Main entry point - run stdio by default."""
    # Check if we should run in SSE mode
    if "--sse" in sys.argv or os.getenv("MCP_TRANSPORT") == "sse":
        import uvicorn

        # Get port from args or env
        port = 3000
        for i, arg in enumerate(sys.argv):
            if arg == "--port" and i + 1 < len(sys.argv):
                port = int(sys.argv[i + 1])
        port = int(os.getenv("MCP_PORT", port))

        # Check if reload is requested
        reload = "--reload" in sys.argv or os.getenv("MCP_RELOAD") == "true"

        print(f"Starting Jarvis Onshape MCP server in SSE mode on port {port}", file=sys.stderr)
        if reload:
            print("Auto-reload enabled - server will restart on code changes", file=sys.stderr)
            # When using reload, we need to pass the module path string
            # and uvicorn will import and re-import on changes
            uvicorn.run(
                "onshape_mcp.server:sse_app",
                host="127.0.0.1",
                port=port,
                reload=True,
                reload_dirs=["./onshape_mcp"],
            )
        else:
            # Without reload, pass the app instance directly
            uvicorn.run(sse_app, host="127.0.0.1", port=port)
    else:
        # Default to stdio
        asyncio.run(main_stdio())


if __name__ == "__main__":
    main()
