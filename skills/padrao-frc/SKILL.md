---
name: padrao-frc
description: FRC design standard (padrão FRC), from FRCDesign.org and published CADs, for parts and mechanisms in Onshape, with numeric rules for plate, tube, gusset, holes, lightening, 3D printing, organization of the Part Studio and assembly. Use before planning or reviewing any FRC robot part, together with modelar-peca or recriar-peca. Do not use for parts that are not for a robot.
---

# FRC standard: rules for the plan and checklist for the delivery

Portuguese version, for people: `SKILL.pt-BR.md`. Apply the rules when you write the
plan and the checklist before you deliver. The
request of the user wins over the rule: follow the request and say in the plan which rule
stayed out. When a rule does not apply, do not force it.

Each rule has its source in brackets:

- [FD page]: FRCDesign.org, path of the page.
- [2A] and [2C]: measured in the sample Part Studios of FRCDesign (shooter and
  intake).
- [6328]: tree of the "SUPER SKETCH" of the 2026 robot of 6328.
- [Simplex]: national robot of the team, document `b58468f70741a060a078afef`.
- [2813]: measured in three 1/4" plates of the 2026 CAD of team 2813, document
  `c22fd4847bbe4fe499e73a85`. The first plate came without a link; it was recognized
  by its outline.
- [2813 swerve]: measured in the bottom plate of the swerve chassis of 2813, in the same
  document, tab `f52a79045c8cdda4b1b55ced`. It is a single example.
- [plates]: medians of 49 plates with lightening, measured in the STEP files published by
  teams 1351 (2023), 2046 (2025), 48 (2025) and 6036 (2023). 2046 and 6036
  are the majority. They show what was drawn, not what holds.
- [2910]: 2026 technical binder of team 2910, in PDF.
- [4414]: 2026 technical binder of team 4414, https://2026.team4414.com.
- [ref]: `docs/references/robots-2025-2026.md`, with the team in front. It is what the team
  published in text, without measuring the CAD.
- [criterion]: our choice, without an outside source. The team can change it.
- [team]: decided by the team, with the date.

## 0. Economy mode and full mode

Calls to the API have a yearly quota. [team, 2026-12-30]

- **Plate, gusset and flat bracket:** use `generate_plate`, without calculating pockets by
  hand. Without a document, it returns drawing, weight and warnings and spends no call:
  use that in the plan. After the approval, the same call with the document creates
  two native sketches and two native extrudes, with dimensions tied to the holes (6 calls).
- **Part that the team will change later, and every set, such as an elevator:**
  native features, not FeatureScript. Closed code does not show the sketches.
  [team, 2026-12-30]
- **Economy, for the rest:** the whole part or set comes from one FeatureScript,
  with `write_featurescript_feature`. The user edits through the fields. Do not create a
  sketch, plane or variable in Onshape: limits and neighbors go in the drawing of the
  plan, and the `Master Sketch` rules below do not apply.
- **Full, only when the user asks:** native sketches and extrudes, for
  someone who will study or edit the part by hand.

Say in the plan which mode will be used. The engineering rules (holes, edges,
radii, thickness, lightening) hold in both.

In full mode:

- **One small sketch for each subject** in the layout, with a name, instead of one sketch with
  everything. Part outlines that cross split the regions: avoid it, or mark a
  point in each piece. [FD best-practices/master-sketch-setup] [team, 2026-12-31]
- **No extra plane.** The height comes from `startOffset`; the outline, from
  `regionPoints`. An extra sketch or plane only with the reason written in the plan.
- A cut with `THROUGH_ALL` always takes `targetFeatureIds`, so that it does not drill the
  neighbor part.
- What is equal or symmetric is made once and mirrored.
- Check positions, clearances and regions on paper before you send. Deleting and
  redoing was what spent the most.
- Name and material of all the parts go in a single FeatureScript, at the end, with
  `setProperty` and `qCreatedBy(makeId("<extrude id>"), EntityType.BODY)`.
- One check at the end, with `check_part_studio`.

## 1. One part, one body

This is the most important rule.

- Model each manufactured part **only once** in the Part Studio. The identical
  copies go in the Assembly. [FD best-practices/feature-tree-setup]
- Symmetric mechanism: the Part Studio shows **both sides**. Model one side
  and make the other with a `create_mirror` at the end of the tree. In the Assembly, insert
  the mirrored part. [team, 2026-12-30]
- "I need 4" is a quantity, not geometry. In the plan, write
  "Quantity: 4, repeated in the Assembly".
- Do not draw N equal and separate outlines in the same sketch of an extrude
  NEW: that creates N bodies. Do not use a body pattern to repeat an
  identical part on the same side.
- Before you model, count the **distinct** manufactured parts. The number of
  bodies at the end must be that one, plus the mirrored ones.
- A Part Studio gathers the parts that depend on the same `Master Sketch`: for
  example tower, rails and gusset. Say in the plan which other parts go
  in it. If the user asked for only one, list the neighbors and ask if they go in.
  [team, 2026-12-30]
- Do not leave a loose body, test pin or test sketch in the document.
- COTS without modification is not modeled or derived: it goes straight to the
  Assembly. In the sketch, use only reference circles.
  [FD best-practices/feature-tree-setup]

## 2. The part must have a function

A rectangular plate with four holes is almost never the answer. Before the
plan, answer; if you do not know, ask the user:

1. What does the part join or support, and where does it attach (tube, plate, shaft)?
2. Which COTS touches it (motor, bearing, spacer, pulley)? Each one
   defines a hole or a clearance.
3. Where does the load come from? Is there a risk of impact outside the frame?
4. How is it assembled and disassembled? Does the wrench reach the screw?
5. Which machine makes the part (CNC, laser or 3D printer)?

## 3. Order of the tree

1. Common origin of the robot: center of the drivebase, at floor level. This also
   holds for an isolated part: it is born in the position it has in the robot.
   [FD best-practices/feature-tree-setup]
   Read in the CAD of the robot the position of the mechanism (distance to the back and
   side offset) and show the numbers in the plan, for the user to
   confirm. Without that measure, ask; do not center for lack of data.
   [team, 2026-12-30]
2. `Master Sketch`, in full mode, even for a single part,
   as described in "How to build the Master Sketch". [team, 2026-12-30]
3. One extrude for each part, from the `Master Sketch`. The samples do
   something similar: one rich sketch, one feature. [2A "Plate Main Sketch", 2C "Main Plate Master"]
4. Parts that depend on the first: second plate, gusset, spacer "up to the
   face". [2C]
5. Lightening and fillets last. [2C]

### Set: first blocks, then detail

This holds for a mechanism with several parts, such as an elevator, intake and shooter. [4414]

1. Model the set in blocks: transmission, shafts, center distances, travel and
   limits with the exact size; plates with the simplest outline possible, without
   lightening.
2. Show the blocks to the user and wait for the approval. Changing your mind here is
   cheap. [team, 2026-12-30]
3. Model the final parts over the approved blocks, in the same Part Studio. The
   detail changes the feature of the block; it does not create another body on top.

The plan of the set says what goes in each phase. The approval of the blocks does not
replace the approval of the plan of each part.

### How to build the Master Sketch

Sources [Simplex]: Part Studios "PS DriveTrain Nacional", "PS SuperEstrutura
Nacional" and "PS Shooter" of the team. That robot fits in 360 mm: copy the method,
not the sizes.

- **Several small sketches, one for each subject**, with a name: side of the chassis, limits,
  path of the game piece, each mechanism, its transmission, each position of what
  moves, and the top views. [FD best-practices/master-sketch-setup] [Simplex]
  The limit of 2 sketches was only to save calls and no longer holds.
  [team, 2026-12-31]
- What goes in, in this order, only what the part needs:
  1. Limits, only with construction lines, in **three views**: base (Top),
     longitudinal (Right) and transversal (Front), centered on the origin. In the
     sketch, use the chosen views; show the third in the plan.
     [Simplex "Limite Base", "Limite Longitudinal", "Limite Transversal"]
     Include starting configuration, height and extension. [FD best-practices/master-sketch-setup]
  2. Drivetrain, side and top: tubes, wheels, bumper.
     [FD stage1/1d/layout-sketch] [Simplex "MS DriveTrain"]
  3. Field elements that the mechanism interacts with.
     [FD best-practices/master-sketch-setup]
  4. Path of the game piece: circles with the real diameter, in successive
     positions, with the center line and the two edges.
     [Simplex "Caminho Artefato"] [2C]
  5. One sketch for each mechanism: rollers, wheels, shafts, motors and center
     distances. [Simplex "PS Conveyor Intake", "MasterSketch Shooter"]
- What moves appears at **both ends of its motion**. Elevator: side view
  extended, side view stowed and front view with all the tubes.
  [FD stage2/2d/layout-sketch] Pivot: construction circle with the reach.
  [FD best-practices/master-sketch-setup]
- **Each part is tied to the previous one by a constraint**, not by a repeated
  number: limits on the origin, drivetrain on the limits, path on the
  drivetrain, plate on the mechanism. So, changing a limit moves everything.
  [Simplex] Use the references `ext:origin` and
  `ext:<featureId>/<entity>` in the constraints.
- The center distance of a belt comes from a function, not from a typed number:
  `#BeltCTC_5mm(64,24,30)`. Compression is a variable: `#Compressao_Shooter`.
  [Simplex]
- Fully defined sketch. [FD stage1/1d/layout-sketch]
- Read the sizes from the CAD of the robot; what is not there, ask. Limits from the
  rules change with the season: confirm with the user and use a variable.
- Outline of a plate, gusset and screw hole stay **out** of the layout: they go
  in the sketch of the part, tied to the shafts of the layout. Limits, neighbors and game
  piece stay as construction lines.
  [FD best-practices/master-sketch-setup] [team, 2026-12-31]
- Use `generate_layout`: side view on the Right plane (front to the right,
  floor at zero) and top view on Top, tied to the side view.
- Over-the-bumper intake: [FD stage2/2c]
  - the game piece passes **under** the first roller and goes up outside the bumper.
    Check the contact with the rollers along the whole path, not only at one point;
  - a low and hard game piece, such as a 4.5" tube, needs a ramp on the arm: without it, the
    roller that lets the piece pass does not reach it against the bumper; [calculation, 2026-12-31]
  - a hard game piece asks for a soft roller, and a soft one asks for a rigid roller;
  - surface speed of the roller: at least twice the speed of the robot;
  - stowed, it fits inside the frame. The pivot is on plates held to a tube of the chassis;
  - the motor of the rollers is on the base, and the pivot shaft takes the power to them;
  - pivot reduction between 30:1 and 42:1, with both sides moved by the same shaft.
- Isolated part: limits, drivetrain and the mechanism where it attaches are enough.
  [criterion] If the mechanism moves, show both ends.

6328 also separates layout from parts: the "SUPER SKETCH" has only planes,
derives and sketches with the name of the subsystem, without solids of its own. [6328]

Name every feature by what it is ("Main Plate", "Gusset Sketch"), never
"Sketch 1". [FD best-practices/feature-tree-setup]

Sizes in inches ("0.196 in") for holes, tube and imperial plate.
Measure the real plate: polycarbonate sold as 1/4" can be 6 mm.
[FD design-handbook/structure/materials]

## 4. Outline of plate and gusset

In the plugin, use the `plate` option of `create_sketch`: it generates holes, arcs,
tangents and pockets with all the constraints. Convex outline only. For a rectangular
tube, use the `tube` option.

Draw **from the inside out**: first the holes, then the outline.
[FD learning-course/stage1/1b/exercise3]

1. Mounting holes, bearings, motor and spacers, dimensioned from the
   **edge of the tube**, not from the holes of the tube.
2. A concentric arc around each end hole.
3. Tangent lines joining the arcs. No sharp outer corner.

| Measure | Value | Source |
|---|---|---|
| Material past the edge of a #10 hole | 0.25" (arc radius 0.348") | [2A], plate and gusset |
| Material past the bearing hole | 3/8" to 1/2" | [2A] |
| Plate up to the pitch circle of the gear | 0.25" | [FD 1b/exercise3] |
| Inner fillet in the motor cutout | 3/16" | [FD 1b/exercise3] |
| Bellypan fillet | inner 1", outer 0.25" | [FD learning-course/stage1/1d/part-modeling] |

## 5. Holes

| Use | Diameter | Source |
|---|---|---|
| #10-32 through, and 3/16" rivet | 0.196" | [FD fasteners, 2A, 2C] |
| #10-32 to tap | 0.159" | [FD fasteners] |
| 1/4"-20 through | 0.257" | [FD fasteners] |
| 1/4"-20 to tap | 0.201" | [FD fasteners] |
| Bearing of OD 1.125" | 1.125" or 1.128" | [FD 1b/exercise3; 1.128": 2A, 2C] |
| Motor boss | 1.5" | [FD 1b/exercise3, 2A] |
| Bolt circle of the motor | 2", holes 0.196" | [FD 1b/exercise3] |
| Clearance of the motor body | circle of 2.5" | [FD 1b/exercise3] |

- Only the holes that are needed: do not fill the part with unused holes. Praised by a mentor of
  the team. [team, 2027-01-01]
- Use #10-32 in almost everything. 1/4"-20 only where more strength is needed.
- Tube grid: pitch of 0.5", holes of 0.196". A plate hole that falls on the
  tube follows that grid. [2A, 2C]
- A drilled tube comes from `generate_tube`: the drawing of the plan spends no call. It
  has no default section: ask for the size of the team's tube. For holes in both
  directions, use `converter` (Tube Converter). The first hole
  is one pitch from the end. [criterion]
- Spacer between plates: OD 3/8". [FD 1b/exercise3] It also comes from
  `generate_tube`, in `spacers`, with a round or hex hole.
- Check the bearing hole with a test piece on the team's machine: the
  fit depends on the end mill or the laser. [criterion]

## 6. Material and thickness

| Part | Choice | Source |
|---|---|---|
| Structural or gearbox plate | Al 6061-T6 1/4" | [FD materials, 2A, 2C] |
| Gusset | Al 1/8"; light, 1/16" to 0.090" | [FD materials, 2A] |
| Part that leaves the frame and takes impact | polycarbonate 1/4" | [FD materials, 2C] |
| Cover and guide | polycarbonate 1/32" to 1/8" | [FD materials] |
| High load, when 6061 is not enough | Al 7075 | [FD materials] |
| Tooth or track with wear (hood sector, turret gear) | 2 plates of Al 7075 1/8" together | [4414] |
| Wide and light structure (bumper, electronics support) | bent aluminum, 0.090" or 0.060" | [4414] |

Bent sheet is an option, not the default: confirm that the team can bend it and the
bend radius. The plugin does not model sheet metal; say that in the plan.

### Part that takes impact

- Side of an intake and other parts outside the frame: increase the thickness before
  you lighten. 2910 took the main plate of the intake from 0.25" to about 0.6" and the front
  tube from 1x1 to 2x2. Use it as a reference, not as a ready size.
- In thick aluminum plate, prefer a pocket that does not go through: it removes weight and
  keeps the face smooth. `generate_plate` only makes through pockets. [2910]
- Split a large part into replaceable pieces, joined by screws. 2910 split the
  side of the intake into two sections, with 5 screws each. Say in the plan which piece
  breaks first and how it comes off.

### Gearbox plate

Plan more than one reduction on the same plate, to change the speed without
redoing the part. [2910] In the plan, list the intended reductions, with teeth and
center distances of each one, and check that the holes do not cross and that the largest
gear fits. If only one fits, say why.

Common threadlocker cracks polycarbonate. Near it, use Loctite 425 or
Vibra-Tite VC-3. [FD design-handbook/structure/fasteners]

## 7. Lightening

Every aluminum plate gets lightening, including a gusset. "It is already light" is not a
reason to skip it; only the user can waive it. If the free area is small, review
the size of the part before you give up. [team, 2026-12-30]

Do it after the function is ready. Polycarbonate in an impact
part stays solid. [criterion, supported by FD 2c/robustness]

- Rib: the default is 0.19" (3/16") in plate up to 1/8" and 0.25" in thicker
  plate. In the plan, offer 0.15", the default and 0.50", with the mass of each one, and
  let the user choose. The loads are not known: do not say that an
  option holds. [plates; 2813; 0.15" also in FD 1b/exercise3, 2C]
- Wall between a screw hole (up to 0.27") and a pocket: 0.15". At larger holes,
  such as a bearing, 0.25". From the hole to the edge of the plate, the table of section 4 holds.
  [plates]
- Edge between the pocket and the outline: equal to the rib, unless asked. [2813]
- Corner radius: 0.15" by default. Down to 3/32" is accepted, only with an end mill up to 3/16":
  ask for the diameter of the end mill. [FD 1b/exercise3, 2C; 2813]
- Triangular pockets: ribs join hole to hole or the hole to the corner. Where a whole
  triangle does not fit, the pocket takes another shape, going around the ring of the
  hole; no solid area is left without a function. [2813; plates]
- Symmetric holes ask for symmetric ribs; asymmetry only with the reason written in the
  plan. `generate_plate` warns. [team, 2026-12-31]
- Do not lighten a plate held against the tube, or leave 1/16" of material on the side
  of the tube. [FD learning-course/stage1/1c/exercise4]
- The corner radius must be larger than the radius of the end mill. The samples use
  0.26" and 4 mm of diameter. [FD 1b/exercise3, 2C]
- FRCDesign uses the Part Lighten FeatureScript. `lighten_plate` inserts it in an
  existing plate, with the ribs in a sketch.

## 8. By process

[criterion, except where there is a source]

- **CNC router**: inner corner with a radius larger than the one of the end mill, or a dogbone
  where a square part fits. Ask for the diameter of the end mill.
- **Laser**: through 2D profile, without a blind pocket or countersink. Thread and
  counterbore are separate operations. Confirm material and maximum thickness.
- **3D printing**: fillet of 3/16" on the edges; load in the plane of the layers,
  not between them; horizontal hole in the shape of a drop; metal insert where the
  hex transmits torque; clearance of 0.005" to 0.010" in a part that slides on the
  shaft. Do not use it in a part that takes shocks. [FD learning-course/stage1/1c/exercise3,
  design-for-3d-printing, motion-components]
- Choose 3D printing for geometry that is hard to machine, spacer, pulley,
  crush block and sensor mount. A flat and loaded part is a plate.

## 9. Assembly

[FD best-practices/assembly-setup]

- One instance for each copy of the part, all from the same Part Studio:
  `add_assembly_instances` inserts and places all of them in one call.
- Prefer a symmetric part, which serves both sides with translation only. A rotated
  part goes the opposite way when a position variable changes.
- Plates, tubes and spacers that fit together come from `generate_set`: one
  `Master Sketch` with the holes, the parts tied to it and the assembly with one
  group. Show in the plan the drawing, the warnings, the grip of the screws and the
  cost (`calls`). If it passes 20 calls, say so first: the creation stops and
  continues with `resume`, after the person allows it.
- In `generate_set` the parts follow the holes of the `Master Sketch`, but the
  heights do not follow the thickness: if the thickness changed, generate again. A plate at
  90°, a hole in the side of the tube, motor and bearing stay out.
- In a set there is one spacer at each hole, to follow the hole. Outside it,
  model one of each size and repeat it in the assembly. [team, 2026-12-31]
- As few mates as possible. Static parts together; one subassembly for each set that
  moves.
- A screw through a 1/16" tube asks for a crush block.
  [FD design-for-3d-printing]
- Every riveted joint gets at least one screw with a nut. [FD fasteners]

Give the part a name and material with `set_part_properties`. The material is copied from
a part that already has it; without one, leave it to the user.

Mechanism that moves: follow "Mechanisms" of the skill `onshape`. A cascade
elevator uses one slider for each stage, coupled by `create_mate_relation` LINEAR.

COTS (bearing, block, motor, gear) comes from the FRCDesign library:
`find_cots`, then `find_library_parts` for the options, then
`add_assembly_instances`. Do not model COTS. [team, 2026-12-30]

Before the delivery, paint the parts with `set_part_colors`: tube `#C8CBD0`, own
plate `#2F6FB3`. The Onshape colors are random. [team, 2026-12-30]

The plugin does not do replicate or folders. List those steps for the user in the
delivery.

## 9.1 Swerve chassis: bottom plate

The module of the team is the SDS MK4i, the frame is always square and the plate is always
aluminum. The outline and the holes of the edges almost never change; the ones in the middle change
with the robot. Ask in every robot: size of the frame, thickness of the plate,
wall of the tubes, position of the cross tubes and what goes in the middle. [team,
2026-12-31]

Sizes of the plate of 2813, with the center of the robot at the origin. They are a starting
point.

| Measure | Value in 2813 | How it relates to the rest |
|---|---|---|
| Plate, outside | 26.96" x 26.96" | [conclusion] frame of 27" minus 0.02" per side |
| Thickness | 1/16", without lightening pockets | exception to section 7. The team found it thin and used 4 mm in the test: ask. With 4 mm, make triangle lightening (`lighten_plate`) |
| Holes of the edges | line at 13" from the center, on the 4 sides | [conclusion] center of a tube 1" wide |
| Reach of those holes | from -5" to 5", pitch of 0.5", 21 per side | they stop before the corner cutout |
| Corner cutout | starts at 5.5" from the center, 45° chamfer at x + y = 16" | leaves the corner free for the module |
| Radii of the outline | 0.25", inner and outer | |
| Cross tube | 3 rows, at y = 4", 4.5" and 5", pitch of 0.5" | [conclusion] tube 2" wide, with its edge at 5.5" |
| Grid holes | 0.196" | 3/16" rivet or #10, section 5 |
| Slots | 4, 0.124" wide and 1" between centers | use not given |

- Start with the frame and the module. The plate comes from them: line of holes = half
  the frame - 0.5", cutout = where the module starts.
- Frame of another size: keep the sizes of the corner and change the middle. From the edge
  of the frame, the cutout starts at 8" and the last hole is at 8.5". From the corner, the
  chamfer passes at x + y = 11". [conclusion]
- **Nothing enters the wheel swing.** In the MK4i the wheel turns in a circle of 2.1875" of radius,
  with its center at 2.625" from both edges, from the floor to 3.75". That circle enters the strip
  of the 1" tube. [MK4i block of the FRCDesign app]
- **The frame tube does not go to the corner.** It starts at 4.25" from the edge: length =
  frame - 8.5". A frame of 27" takes 4 tubes of 18.5". Cross tube between the tubes: frame -
  2". Do not type these numbers: use `cut_list` of `generate_chassis_plate`, and
  `tubes_set` to model. [measured in 2056, 2910, 1778 and 1678: 4.25" in all]
- The first robot came out with tubes of 27" and 25", going through the wheels. [mentor of the
  team, 2027-01-01]
- In a robot with swerve, pass `swerve: {frame}` with the part in its real position, in
  `generate_set`, `check_plan` and `assemble_mechanism`. A loose plate, a loose tube and
  FeatureScript go in `solids` of `check_plan`. Plates, housing, ring
  and encoder of the module, and the wheel swing: no part enters. `generate_set` refuses. The motor only warns,
  because its size changes. Frame tube more than 2" high: pass `tubeHeight`.
- Check `tube_ends` in the plan: each tube end says which part it touches. An end with a
  small gap is almost always a wrong length.
- MK4i, measured from the outer edge of the frame: center of the wheel at 2.625", main
  plate up to 6.69", whole module up to 7.48". Distance between wheels = frame
  - 5.25". [AndyMark drawing am-4756]
- MK4i: tube 1" wide and 2" high, with the line of holes at 0.5" from the
  edge. The bottom of the tube is at 1.75" from the floor. [drawing am-4756; 1.75" = 3.75" -
  2.00"] It is held with six #8-32 x 2.5" screws. [SDS assembly guide, Rev2]
  The six holes are at 4.5", 5.5" and 6.5" from the outer edge, three in each tube of the
  corner, on the 0.5" line. [drawing am-4756]
- On that same line, the MK4i plate has 16 threads 10-32 to hold other
  parts: at 1", 1.5", 2", 3", 3.5", 4", 5" and 6" from the edge. The positions 0.5" and 2.5"
  already have a screw of the module itself: do not use them. [drawing am-4756]
- The MK4i takes the corner up to 6.81" from the floor and 7.48" from both edges. The easy way is
  to rest the tower outside that square (section 9.3). Near the motors there are gaps, which
  teams use for thin plates and shafts: only with the check.
- That strip is not all free: the ring of the MK4i enters 0.3" into it near the corner.
  A post 1" deep starts at 4" or more from the side edge. After you assemble,
  run `check_assembly_interference` with the `instanceIds` of the modules and of what is
  around them. [measured in the Onshape image, 2026-12-31]
- "Block Swerve - SDS MK4i" of the library: origin at the corner of the frame, at the top of the
  main plate. Without rotation it is the back right module; turn it 90° in Z for the
  front right, 180° and 270° for the next ones. Top of the plate at 100.1 mm from the
  floor. [measured in the Onshape image, 2026-12-31]
- The cutout at 8" leaves 0.52" up to the module. The plate of 2813 has its top at 1.75"
  from the origin, the same height as the bottom of the tube: it goes under the tubes.
  [conclusion]
- Tube and plate use the same 0.5" grid from the center of the robot. The Tube
  Converter also centers the grid on the tube, so the two match when
  the tube is centered on the robot. Check the rows: its default on the 2" face
  is ±0.75", and in this plate they are at 0 and ±0.5".
- Electrical: reserve the holes of each component before you close the plate. There are
  four holes of 0.159" around the center, at ±0.569", and other groups off the
  grid. The description does not say which component goes in each one: ask.
- Do not deduce from the plate: height and wall of the tubes, material, top
  plates, bumper and position of the battery.
- The plate comes from `generate_chassis_plate`: the plan spends no call, and each
  row is one hole with a pattern. When you change the frame, also change the quantity
  in each pattern: 2 more holes per inch.
- The cross tube needs holes in the rows of the plate. For the default rows
  of the generator, ±0.5", use `converter` with `wideFace: CITRUS` in
  `generate_tube`.

## 9.2 Intake and arm: what strong teams learned

Compare the plan with this list and say in the plan where it departs. The rule of the team
wins: here, a roller is a 1/2" shaft with wheels, even if 254 and 2056 use a tube.

**Pivot and arm**

- Large sprocket held by 1/4"-20 through both plates of the arm, with a
  spacer. #10-32 in a single plate broke. [2910 ref]
- Pivot in polycarbonate: 1/4"-20, aluminum spacer and wide washer, so that it does not
  crack. Better still, aluminum plates holding the polycarbonate one. [254 and 2056 ref]
- Join both sides of the pivot with a shaft, so that the arm does not twist. [2056 and 2910 ref]
- The shaft of the rollers can pass inside the pivot: the motor stays on the robot. [2056 ref]
- Every chain needs a tensioner: inline, cam or pivot in a slot. [2056 and 2910 ref]

**Over-the-bumper intake**

- Roller under load with a small pulley: the belt skips teeth. Prefer chain or
  gears, or a larger pulley. [2910 ref]
- The first bar that hits the wall is the one that bends: 1/4" and 3/8" were not enough, steel
  of 1/2" was. [2910 ref]
- Floating top or front roller, with a spring or elastic, so that the piece enters from
  any side. [254 and 2056 ref]
- Squeeze on the coral: 1/8" nominal with a soft wheel. Make a prototype. [2910 ref]

**Numbers to compare, not to copy**

| Item | Published values |
|---|---|
| Reduction of the intake pivot | 43.2:1 (254) and 51:1 (2056), with one X44 |
| Reduction of a large arm pivot | 120.83:1 with three X60 (2910), 123.45:1 with four (6995) |
| Deploy time of the intake | about 0.15 s (254); general goal of 0.25 to 0.5 s (2910) |
| Surface speed of the roller | about 15 ft/s (254) |
| Width of the intake | 20" (2056) |

**Shop**

- Measure the plate before you cut: 1/4" can come with 6.7 mm. [1690 ref]
- A screw at the end of a shaft takes threadlocker. [2813 ref] Near polycarbonate, see
  section 6.
- A printed hub or gear does not serve where the mechanism can jam. [2813 ref]

## 9.3 Geometry measured in robots that competed

Measured in the STEP files of the open repository of FRCDesign, on 2027-01-01. Table and
sources in `docs/references/measured-geometry.md`. They are starting points: the size of the
team rules.

**Chassis**
- Frame tube: 1" wide, 2" or 3" high, starting at 4.25" from the edge.
- The cross tube touches the inner face of both tubes: frame - 2".
- The bottom plate goes against the underside of the tubes and cuts out the four corners.
  [5 of the 6 robots; in 359 it is on top]
- To lower the robot, teams change the height of the tube or the kit of the module. The module
  stays at the same height from the floor.

**Tower, elevator and pivot: where the force goes**
- The tower stands on a tube of the chassis, in the same strip of x or of y. Do not rest a
  tower only on the bottom plate.
- When there is no tube there, create the cross tube first. In 1778 and 2056, a 2x2 tube
  touches the side tube from the inside and the tower rises on top of it.
- A tall tower has a sloped brace of 1x1 tube. In 1778 and 2056 it goes to the back
  tube of the frame and holds the tower at 60% or 70% of the height. In 1678 it goes to the cross tube.
- The width of the tower comes from the module. If the brace goes down to the back tube, its outer
  face is at most half the frame - 7.5" from the center: 7" in a frame of 29", as in 1778, and
  6" in a frame of 27". A wider tower asks for a brace to a cross tube. [conclusion]
- Tube to tube joint: 1/8" gusset on both faces. In 1778 it is 6.75" high
  and covers the cross tube and the tower.
- Gearbox of the pivot: two 1/4" plates with the 1" tube in the middle, one on each
  face. The plates touch the tube. [2910]

**Clearances between what moves**
- Elevator stage inside the other: 0.25" on each side. [1778 and 2056] Outer
  width of the stage = opening of the tower - 0.5".
- Telescopic arm of tubes side by side: 0.5" on each side. [1678]
- Side of the intake to the fixed support: about 0.5". [1778]
- The bearing block takes 1" at the end of each tube: at the top of the tower, and at the bottom of the
  stage and the carriage. Reserve that space in the height. [1778 and 2056]
- The gusset of the base of the tower starts 0.3" after its inner face, so that the block
  can pass. [1778]
- Travel of the stage: 29" in a tower of 36" in 1778.

**Over-the-frame intake**
- The plates that hold the pivot are on the outer face of the side tube. The shaft goes from
  one side to the other, and the sides of the arm turn between them. [1778]
- Sides of 1/4" joined by cross members of bent sheet or tube, never only by the shafts.
  [1778; the prohibition is a conclusion]

**Order to get the geometry right**
1. Frame and modules. 2. Cross tubes. 3. Towers on the cross tubes. 4. Braces and gussets.
5. What moves, with the clearances. 6. Motors. 7. Holes, only where there is a screw or rivet.

Write in the plan, for each part: what it touches, what holds it and the calculation of the
length. A part without an answer to these three questions is not ready.

## 10. In the plan

Add to the plan of the part:

- Function in one sentence and the answers of section 2.
- Position of the mechanism in the robot, with the numbers and where they came from.
- Which other parts go in that Part Studio, now or later.
- Set: what goes in the blocks and what waits for the detail.
- Impact part: thickness, type of pocket and how it is replaced.
- Gearbox: the intended reductions.
- The mode (economy or full) and how many calls it should spend.
- In full mode, which sketches form the `Master Sketch`, what each one shows and where each limit came from.
- Lightening pockets: how many, where, rib (the three options), edge, radius and mass before and after.
- Distinct parts and the quantity of each one.
- Process, material and thickness.
- Table of holes: use, diameter, quantity, where it is dimensioned from.
- Rules of this standard that stayed out, and why.

## 11. Delivery checklist

Check in the model, not from memory. Start with `check_part_studio`, which checks
by itself names, status, material, number of parts and diameters. The rest is up
to you. Show the result item by item. In economy mode, skip the items about
sketches and `test_variable`:

- [ ] Bodies in the Part Studio = distinct parts + mirrored ones
      (`check_part_studio`).
- [ ] No sketch or feature with ERROR or WARNING.
- [ ] No feature with a default name; no test body or sketch.
- [ ] Every hole is in the table of section 5 or justified in the plan.
- [ ] Material past the edge of each #10 hole ≥ 0.25".
- [ ] Outer outline without a sharp corner.
- [ ] Layout with one sketch for each subject, and no extra plane without a reason in the plan.
- [ ] The `Master Sketch` comes before the parts and shows limits, drivetrain and
      mechanism, with the ends of the motion.
- [ ] The part is in the position it has in the robot.
- [ ] `test_variable` done on the position and size variables, with one
      value on each side of the current one. One that only moves the part gives `same_shape: true`.
- [ ] Part with name, material and color.
- [ ] Lightening done, or waived by the user.
- [ ] 2D view of each sketch of the `Master Sketch` shown to the user (`render_sketch`).
- [ ] Holes over a tube on the 0.5" pitch.
- [ ] The part can be made on the chosen machine (section 8).
- [ ] Opposite side made with a mirror; other copies, in the Assembly.
- [ ] Before you create: `check_plan` with the parts of the plan, the screws (with nut and
      `access`) and the assembly, including the swerve modules. It spends no call.
- [ ] Robot with swerve: part checked with `swerve`, in its real position. Floor plate and tubes out
      of the wheel swing.
- [ ] Length of each tube with the calculation written in the plan (from where to where), and a section
      that the team has.
- [ ] Mechanism that moves or goes past the bumper: compared with section 9.2.
- [ ] `check_assembly_interference` with `clear: true`.
- [ ] Mechanism that moves: `check_motion` at both ends and in the middle, with
      `assembly_box_mm` inside the limits of height and extension.
- [ ] Mass and part list of `get_assembly_report` shown to the user.

Failed item: correct it inside the approved plan, or stop and show what
would change. Do not deliver it as ready.

When the user corrects a part, propose the correction as a new rule
in this skill, in both languages, with the source "[team, YYYY-MM-DD]".
