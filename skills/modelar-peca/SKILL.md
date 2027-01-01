---
name: modelar-peca
description: Modeling chat (modelar peça). The mentor describes a part in text and gives the target Onshape document; Claude asks what is missing, shows the plan, waits for approval, models with native features and variables and returns images and measures. Use when someone describes a part to model in a document. Do not use to recreate a part from a link to an existing CAD (use recriar-peca) or when the reference is an image or drawing (use vision-decompose first).
---

# Model a part: ask, plan, approve, model, deliver

Portuguese version, for people: `SKILL.pt-BR.md`. Reply in the language of the person.

> **The Onshape API is off.** The tools of this plugin that talk to Onshape stop without sending anything. Do not ask to turn it on: use FeatureScript pasted by the user in the browser, with `docs/public-part-step-by-step.md`. The text below only holds in full if a person turns the API on.

Input: the description of the part, in text, and the target document. The flow
has five steps and one mandatory stop for approval. Count the
requests to the API and give the total at the end. Load the skill
`onshape` too: it has the conventions of units, planes and checks. If the part
is for an FRC robot, load `contexto-equipe` and `padrao-frc` before the questions and follow them in the plan.

Plate, gusset and flat bracket come from `generate_plate`: the drawing of the plan spends no
call, and the part is born with native sketches. Drilled tube and spacer come from `generate_tube`, in the same way. The bottom plate of the swerve chassis comes from `generate_chassis_plate`. Plates, tubes and spacers that fit together come together from `generate_set`, with the assembly. For the rest, the default path is the **economy mode** (section 0 of `padrao-frc`): the whole part in
one `write_featurescript_feature`, with the main sizes as fields. Step
4 below describes the **full mode**, with native features, used only
when the user asks for it.

## Fixed rules

- **The explicit approval of the plan of each part is mandatory, even in an
  unattended run.** Without an "approved" (or a clear equivalent) from the
  user for the plan of that part, do not call any writing
  tool. A general permission to "run by yourself" does not count as
  approval of a part.
- Write only in the target document. Never change another document.
- Do not delete or share documents. Never `delete_document` or
  `isPublic`.
- COTS parts (screws, nuts, bearings, motors, catalog profiles)
  are not modeled, only listed.
- Sizes that the team will want to change become variables in a Variable
  Studio. Do not leave a loose design number in a sketch or extrude. In economy
  mode, they become fields of the feature.
- A repeated part is modeled once. The copies go in the Assembly.
- In full mode, one feature at a time, with status OK before the next.
- Before the first real call to the API, tell the user if they asked for that.

## 1. Input

- Description: shape, sizes, holes, material, manufacturing process.
- Target document: link or id. Read the link with the rules of
  `copiar_documento` (/w/ uses that workspace; a link without a workspace uses the
  main one). A /v/ or /m/ link cannot be a target: versions do not accept
  writing. Ask for a /w/ link.
- No document: ask if a new one should be created with `create_document`
  (never public) and with what name.

## 2. Questions (a single message)

Before you plan, list in a single message everything that is missing. Ask only
what changes the model:

- sizes without a value or ambiguous (total or between centers, radius or diameter);
- material and thickness;
- process: CNC router (dogbones in the inner corners, diameter of the end mill),
  laser cutting, 3D printing or machining;
- holes: diameter, clearance, through or blind, reference position;
- reference plane and origin (where the zero of the part is);
- responsible team (for the record in the description).

Use default values only when the user says "you can assume", and list each
assumed value in the plan.

## 3. Plan and mandatory stop

Present:

- Variables: name, value and what they control.
- Feature tree in order: plane or face, sketch (main entities and
  constraints), operation (extrude NEW/REMOVE, fillet, chamfer, pattern...) and
  which variable each size uses.
- What stays out (COTS, cosmetic details) and the assumed values.
- For an FRC part, the items of section 10 of `padrao-frc`.
- Mode and estimate of requests: economy, 6 per send; full, 1 per
  sketch or extrude, 6 for names and materials, 5 for the final check.
- Name of the document and the record text of step 5.

Ask: "Do you approve this plan for the part <name>?" and **stop**. If the user
asks for changes, redo the plan and ask again.

## 4. Modeling

In economy mode: check the numbers on the computer, write the FeatureScript with
name, material and source, send it once and compare `measures` with the plan. To
correct it, send again with the same `fsElementId` and `featureId`.

In full mode:

1. If the document is new: `create_document` with the name and the record
   description. If it already exists: save the record with `editar_documento`
   (`descricao`), only in the target document.
2. `create_variable_studio` and one `set_variable` for each variable. Then one
   `get_variables` to check.
3. For each feature of the approved plan:
   - create the feature;
   - check the OK status in the answer. The measures wait for the single
     check at the end; `trackChanges: true` only to find a problem;
   - if it gives ERROR or WARNING, stop and correct the same feature
     (`update_feature` or `edit_sketch`). Do not stack correction features.
     With `rolled_back: true`, the sketch was already undone: correct the cause and
     call the tool again.
4. Constraint-first sketches, with `#variable` in the dimensions. Known
   issues (BUGS.md):
   - Tie each sketch to the origin (`ext:origin`) or to an earlier sketch
     (`ext:<featureId>/<entity>`). A point at [0,0] is free and does not anchor.
   - Point-to-point HORIZONTAL/VERTICAL dimensions have a sign. The builder orders them by the
     seeds, so put each seed on the right side.
   - `ANGLE` follows the seeds: draw the lines already near the final angle.
     With `#variable`, the value is the angle between the start→end directions.
   - The `changes` block can bring a wrong bbox. To measure, use
     `get_bounding_box`.
5. If you change your mind midway (a feature of the plan does not work), stop and
   show the new plan. Do not model outside the approved plan.

## 5. Delivery

- In full mode, `check_part_studio`: measures, names, materials and one image.
  In economy mode, the answer of the send already brings the measures and the image.
- Table of measures, with a tolerance of 0.01 mm:

| Measure | Requested | Obtained | Difference |
|---------|-----------|----------|------------|

  Minimum items: bounding box (x, y, z) from `measures`, volume,
  number and diameter of the holes, position of the holes.
- For an FRC part, the checklist of section 11 of `padrao-frc`, item by item.
- List of differences and of what stayed out.
- Record text saved in the description:

```
Modeled from a description: <one-line summary>
Team: <team>
Date: <YYYY-MM-DD>
```

- Link of the document and total of requests (writing and checking).
