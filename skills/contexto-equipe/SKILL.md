---
name: contexto-equipe
description: Team context (contexto da equipe), what Claude already learned modeling with the team in Onshape. Preferences decided by the mentor, way of working, which generator to use and what it costs, limits and known errors of the Onshape API and what was or was not really tested. Load at the start of any CAD work of the team, before padrao-frc, modelar-peca or recriar-peca.
---

# Team context

Portuguese version, for people: `SKILL.pt-BR.md`. Engineering rules and their
sources are in `padrao-frc`; Onshape conventions, in `onshape`. Here is what came
from working with the team. The request of the person wins over any preference below.

## How to work

- Show the plan of each part or set and wait for explicit approval. This also
  holds in an unattended run.
- Speak the language of the person, in simple words: whoever asks may not know how
  to program. Say where to click.
- Before spending, say how many calls you will use. Afterwards, how many you used.
- Do not automate the browser or the Onshape session. Do not delete or share
  documents. Do not turn on the API or raise the call limit.
- Keys never go in the chat or in the code.
- Part from another team: record the team and the source link. Learn the style and
  the sizes; do not copy the part.
- Separate what was tested from what was not, and say what the description does
  not let you know.

## Preferences

- A part that the team will edit, and every set, has native sketches. Black sketch
  (fully defined), with dimensions that move the rest.
- A set starts from a Master Sketch of the mechanism in the robot: chassis, bumper,
  floor, game piece, rollers, motors, transmission and stowed position. A map with only
  the holes of the plates is not enough. Plates and screw holes stay out of it.
  [team, 2026-12-31]
- The part is born in its position in the robot. The side of an intake, elevator or arm
  goes on the Right plane; on Top, the mechanism comes out lying down, turned 90°.
  [team, 2026-12-31]
- Through holes only. Do not propose a countersink.
- Lightening in every aluminum plate, symmetric when the holes are symmetric. Offer
  the three rib widths in the plan.
- Chassis plate: triangle lightening, with `lighten_plate`: a single sketch and the
  Part Lighten FeatureScript. The team did not like lightening split into several
  sketches. Ask first
  which tubes rest on the plate and which areas stay solid, such as the one for the battery.
  [team, 2026-12-31]
- Do not leave a solid triangle because of a hole: the team found it strange. The
  hole gets a ring and ribs to the corners or to the next hole, and what is left
  becomes a pocket in whatever shape fits. `lighten_plate` already does this.
  [team, 2026-12-31]
- A new hole goes above the lightening in the feature list and gets a wall by itself. If
  it is loose in the middle of a pocket, Part Lighten warns: run `lighten_plate`
  again or draw a line to it in the lightening sketch. Running it
  again deletes lines drawn by hand in that sketch.
- Do not use CheeseIt!: the team found it heavy and unreliable.
- Loose spacer: one of each size, and the copies in the assembly. In a set from
  `generate_set`: one at each hole.
- Roller of an intake, hopper or shooter: 1/2" hex shaft that turns, with wheels from
  the library. Do not use a thick polycarbonate tube as a roller.
- Tube: ask for section, length, wall and holes before the plan. Without an answer
  about wall and holes, use `converter: {}`: 1/8", holes of 0.196", pitch of 0.5".
- Motor, bearing, block and gear come from the FRCDesign library.
- The diameter of the end mill is not defined yet: the corner radius stays at 0.15".

## Which tool to use

| Request | Tool | Calls to create |
|---|---|---|
| Plate, gusset, flat bracket | `generate_plate` | 6 |
| Tube drilled in both directions | `generate_tube` with `converter` (Tube Converter) | 5 |
| Tube with a loose hole, a stretch without holes or one direction only | `generate_tube` with `holes` | 4, plus 2 for each drilled direction |
| Spacer | `generate_tube` with `spacers` | 4 |
| Belt or chain, without teeth | `generate_belts` | 1 for each group of same height and width, 1 for each height and 2 for the check; 3 more to enter the assembly |
| Prove that the mechanism moves, with an image | `check_motion` with `view` and `overlaps: false` | 4, plus 2 with limits and 3 for each position |
| Tubes of the swerve frame, with the right length | `cut_list` and `tubes_set` of `generate_chassis_plate`, then `generate_set` | the plan says it in `calls` |
| Bottom plate of the swerve chassis | `generate_chassis_plate` | 10, plus 3 for each direction with a cross tube |
| Lightening in an existing plate, or again after changing holes | `lighten_plate` | 7; 7 or 8 to do it again |
| Layout (Master Sketch) of the robot or mechanism | `generate_layout` | 1 for each sketch |
| Parts that fit together, with bearing, shaft and gear | `generate_set` with `components` | the plan says it in `calls`; a component adds nothing |
| Center distance, reduction, belt and chain | `plan_transmission` | 0 |
| Part that the team already has in the templates | `use_template` | 1 for the copy and 3 for all the sizes; 1 to register |
| New assembly, with one subassembly for each set that moves | `assemble_mechanism` with `subassemblies` | 3 for each subassembly, 1 to place everything and 3 for each mate |
| Choose screws and nuts of an assembly | `plan_hardware` | 0 with the assembly in the memory; 1 for each new size of the library, only once |
| Measure a new library part for `generate_set` | `find_cots`, `find_library_parts`, `read_component` | up to 3 for each part, only once |
| Several variables, or several sizes in the same Part Studio | `set_variable` with `variables`, `update_feature` with `features` | 2 or 3 in total |
| Part that does not fit in these | `write_featurescript_feature` | 6 |
| Part from a public CAD, without the API | `docs/public-part-step-by-step.md` | 0 |

The plan of the generators spends nothing (the one of `lighten_plate` spends 2 or 3,
because it reads the plate): redo it as many times as you need. Look at
the drawing before you show it, and read the warnings.

For a set, go in this order: `plan_transmission`, `generate_layout` with the
shafts in `shafts_mm`, and `generate_set` in the same Part Studio, with `plane` and
`layout`, which ties the shaft holes to the layout. The `at` of the hole must be the
same point of the layout. In the second `generate_set` of the same Part Studio,
pass in `existingParts` how many solids the tab already has. Already measured: bearing and
rounded 1/2" hex shaft and 16-tooth #25 chain sprocket. Motor and gear still need
`read_component`. The Kraken X60 of the library has its origin on the mounting face and the
shaft towards +Z: read it with `axis: z` and `seat: origin`. A component does not follow a hole moved in the Master Sketch.

Before you drill the plates, check three things in the transmission: if the store sells
those wheels and that belt (WCP #25 with 1/2" hex goes only up to 24 teeth),
if the chain passes over a screw head, and the direction in which each
roller turns. Belt and chain keep the direction; gears reverse it.

The lightening of the plates of `generate_set` uses Part Lighten: the sketch has only the
ribs, and the wall is the same at the edge and at every hole (`wall`, 0.25").

Ask for the link of the Part Studio tab: the address already has the three ids, and
finding the tab through the API costs a call.

## Onshape: what already went wrong

- **Quota almost over:** on 2026-12-31 the account was at 2,393 of 2,500. Test a new
  tool in the simulator (`tests/onshape_sim.py`), never in Onshape. Before
  spending: `check_plan`, plan with its cost, approval and `set_api_balance` with the ceiling.
- **`429 Too Many Requests`** is not the yearly quota: it is a limit by time, and the
  message says how many minutes to wait. A refused call does not count in the quota.
  Do not insist before the time. It is common when the generators read the sizes at
  the end; in that case they check by the volume.
- **Heavy sketch:** one with 704 constraints passed 30 s without an answer. Split into
  sketches of up to about 250. Another, with only 131, also froze. Probable cause:
  lines tied to one another in a chain. With the points measured straight from the origin,
  the same drawing was accepted. Without an answer, the feature may have been created: look
  at the list before you try again.
- **Dimensions that do not appear, or a red sketch when a dimension is changed on screen:** the
  constraints were created without an identifier. The screen shows only one of the dimensions, and
  editing can give `Sketch could not be solved`, although the status through the API is OK. The
  plugin already adds the identifiers. Sketch created before 2026-12-31: any
  `edit_sketch` on it completes the missing ones.
- **Fully defined** does not appear in the answer. Ask the person to open the
  sketches and say if the lines are black.
- **Stopped midway:** send `resume` to `generate_set`. If a feature turned
  red, the person deletes it first, and it leaves `resume`.
- **New parameter of a native feature:** check in the source of the Onshape standard
  library if it has an initial value. `startOffset` failed, without a message, because
  `startOffsetOppositeDirection` was missing.
- **FeatureScript:** use only letters without accents in the names of functions and fields. A
  `ç` kept the feature from appearing. `box` is a reserved word: it cannot be
  the name of a variable.
- **Variable:** the Variable Studio must be inserted in the Part Studio, above the
  feature, for `#name` to work.
- **After an update of the plugin,** the person runs `/reload-plugins` and, if the
  new tool does not appear, `/mcp`.

## Really tested in Onshape (2026-12-31)

- `generate_plate`: plate with lightening, pockets following the moved hole.
- `generate_tube`: 2" x 1" tube with 78 holes, hex spacer and 2" x 1"
  x 8" tube with the Tube Converter: the holes increase by themselves with the length
  (volume not checked yet).
- `generate_chassis_plate`: 27" frame with one cross tube; volume and holes
  equal to the plan, and the outline followed the change of the frame.
- `generate_set`: two plates, one tube along X and four spacers, with the
  assembly following the Master Sketch.
- `generate_set` with `components`: roller module with 2 sides, 6 cross members and
  21 library parts, in 20 calls with the reading of the wheel and the motor. One
  Part Lighten lightened the 2 sides, with the volume equal to the plan. The mentor checked
  the assembly and the black lines.
- `lighten_plate`: chassis plate with one tube along X. It found a new hole
  in the sketch of the plate and redid the lightening in the same sketch. The ribs to the holes
  came out as in the plan, but they went in through `edit_sketch` and `update_feature`: the
  reading of the plate had no answer that day.

- `generate_layout`: intake layout with 9 sketches in 9 calls, black lines. On
  screen, changing the width of the frame and the distance between the pivot and the roller worked.

- `generate_set` with `plane: Right`, `layout`, `resume` and `existingParts`: arm and base of the
  intake in the Part Studio of the layout, with volumes and positions equal to the plan. Part
  Lighten worked on that plane.
- Assembly that moves: a single assembly, one group for the part that stays still, another for the one
  that turns and one `create_revolute_mate`. That command accepts only a direct instance; for a part
  inside a subassembly, use `assemble_mechanism` with `subassemblies`.
- `assemble_mechanism` with `subassemblies`: subassembly of 2 parts, insertion and a revolute with
  limits pointing to a part inside it, in 7 calls, as in the plan. Onshape
  ignores `fixed` in a subassembly: the mate moved the base. Fix the base by hand, with Fix.
- `TOP_AXIS_POINT` and `BOTTOM_AXIS_POINT` follow the axis of the hole, not the "up" of the robot:
  in two plates lying flat they came out swapped. Check the position after the mate.
- `assemble_mechanism` with `delete` and `move`: both in 1 call.
- `plan_hardware`: found the holes of three plates, one of them loose and two in the subassembly, in
  2 reading calls.
- `update_feature` with `features`: two thicknesses in 3 calls.
- `use_template`: copy of a tab inside the same document, in 1 call.

Only with tests on the computer: `use_template` to another document or changing sizes;
placing in the assembly the screws of `plan_hardware`; the top view of `generate_layout` following the side view; `lighten_plate` creating by itself the ribs to the
holes, a hole below the lightening, a cutout
or a reserved area; chassis plate and lightening with a tube along Y or more than one
tube; loose spacer with a round hole, tube standing up or
along Y, hex spacer in a set and plate of a set with its own
outline. Warn the person when you use one of these for the first time.

No generator calculates strength.

## When the person corrects something

If the correction holds for the whole team, and not only for this part, write the rule
in one or two lines, with the date, and offer to add it here or in
`padrao-frc`, in both languages. The folder of the installed plugin is replaced at each update: the
rule only reaches the other mentors through the repository. Without access to it, deliver the
text ready to send to whoever maintains the plugin. Never include a name, e-mail,
key or private link.
