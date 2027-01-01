---
name: recriar-peca
description: Recreate a part (recriar peça) of a public Onshape CAD as a new part, with native features and variables controlled by the team. Use when the user gives a link to an Onshape document and the name of a part and asks to recreate it, remodel it or "do it from scratch". Do not use to only copy a document (use copiar_documento).
---

# Recreate a part: read, propose, approve, model, compare

Portuguese version, for people: `SKILL.pt-BR.md`. Reply in the language of the person.

> **The Onshape API is off.** The tools of this plugin that talk to Onshape stop without sending anything. Do not ask to turn it on: use FeatureScript pasted by the user in the browser, with `docs/public-part-step-by-step.md`. The text below only holds in full if a person turns the API on.

Input: link of the source document and name of the part. The flow has six steps
and one mandatory stop for approval. Count the API calls and give the
total at the end. If the part is for an FRC robot, load `padrao-frc` too: the
geometry follows the original, the organization of the tree follows the standard.

## Fixed rules

- The source is read only. Never call tools that change the source
  document (create_*, update_feature, delete_*, set_variable, edit_sketch,
  write_featurescript_feature) with its documentId. Only get_*, list_*,
  describe_part_studio, render_*, measure, get_mass_properties,
  get_bounding_box, eval_featurescript (read only) and crop_image.
- COTS parts are not remodeled, only listed. Examples: screws, nuts,
  washers, bearings, motors, catalog gears and pulleys, profiles and
  vendor parts (goBILDA, REV, AndyMark, VEX, McMaster, Misumi).
  Signs: name with a catalog or vendor code, part that comes from another
  document (derived/linked) or imported (STEP/Parasolid) without its own tree.
  When in doubt, ask.
- A repeated part is modeled once. The copies go in the Assembly.
- One feature at a time. After each one, check with describe_part_studio
  (or with `trackChanges: true` in the call itself) before the next.
- Sizes that the team will want to change become variables in a Variable Studio.
  Do not leave a loose number in a sketch or extrude when it is a design
  size.
- Before the first real call to the API, tell the user if they asked for that.

## 1. Input

Read the link with the same rules as copiar_documento: /w/ uses that
workspace; a link without a workspace uses the main one. /v/ link: pass the id of the version
as `versionId` in the reading tools (see step 2). /m/ link: pass
the id as `microversionId` in the same tools.

## 2. Read the original (without changing it)

Spend as few calls as possible. Suggested order:

1. get_elements (or find_part_studios) in the source workspace to find the
   Part Studio that has the part. If the link has /e/, start with that element.
2. get_parts in the Part Studio: confirm that the requested part exists and write down the
   partId. List the other parts and mark the COTS ones.
3. describe_part_studio with `includeFaces: true` in the Part Studio: feature tree with status, faces
   (planes, cylinders with radius), bounding box, volume and images.
4. get_features only if you need the parameters of the features (depths,
   expressions, variables of the source).

Parts that come from another document (the link points to an Assembly): use
get_assembly in the public document. Each instance shows `Document ID` and
`Document Version` of the source. That document is usually private (a direct GET
gives 403), but it can be read by the version through the public document: pass
`documentId` = Document ID of the instance, `versionId` = Document Version and
`linkDocumentId` = id of the public document, without `workspaceId`, in the
tools get_parts, get_features, get_mass_properties, get_bounding_box,
get_body_details and describe_part_studio. In this mode the client refuses
any writing.

If the Part Studio has several parts, separate the faces and measures of the requested part.
The bounding box and the volume of describe are of the whole Part Studio; use
get_bounding_box and get_mass_properties of the part when there is more than one.

## 3. Propose the tree and stop

Present to the user, before any writing:

- Chosen part, source Part Studio and partId.
- Measures read: bounding box, volume, holes (diameter, position,
  through or blind), thicknesses.
- Proposed variables (name, value, what they control).
- Proposed feature tree, in order: plane or face, sketch (main entities and
  constraints), operation (extrude NEW/REMOVE, fillet, chamfer,
  pattern...), and which variable each size uses.
- List of the COTS parts found (they will not be modeled).
- Differences already expected (for example, the source uses a feature that the plugin
  does not have and that will be done in another way).
- For an FRC part, where the original departs from `padrao-frc`. Ask if it should be
  kept or corrected.
- Estimate of API calls for the modeling.
- Name of the new document and the record text (step 6).

Ask who the responsible team is if you do not know. Wait for explicit
approval. Do not model anything without it.

## 4. Model in the document of the team

1. create_document with the approved name and the record description (step 6).
   Never isPublic.
2. create_variable_studio and set_variable for each variable. Then
   get_variables once to check that they all exist.
3. For each feature of the approved tree, in this order:
   - create the feature;
   - check the OK status and the expected effect (bodies, new faces, volume);
   - if it gives ERROR or WARNING, stop, diagnose and correct the same feature
     before you go on. Do not stack correction features. With
     `rolled_back: true`, the sketch was already undone: correct the cause and call
     the tool again.
4. Prefer sketches with constraints (constraint-first), anchored at the origin,
   with dimensions as `#variable`. Holes can be in the same sketch as the
   outline: the extrude NEW leaves the inner loops empty.

## 5. Compare with the original

Compare the new part with the original and list the differences in a table:

| Item | Original | New | Difference |
|------|----------|-----|------------|

Minimum items: bounding box (x, y, z), volume, number and diameter of the
holes, position of the holes, number of faces by type. Show an iso image of
both (describe_part_studio with views=["iso"]). Default tolerance: 0.01 mm in
the sizes and 0.1% in the volume. Say what stayed out on purpose (COTS,
cosmetic details) apart from what differs without intention. For an FRC part, also
show the checklist of section 11 of `padrao-frc`.

## 6. Record

The description of the new document must have:

```
Recreated from: <source link>
Source part: <name of the part> (partId <id>)
Team: <team>
Date: <YYYY-MM-DD>
```

If the document already exists without a description, save it with `editar_documento`
(`documentId` + `descricao`), only in the document of the team, never in the source.

## Known issues (see BUGS.md)

- Point-to-point HORIZONTAL/VERTICAL dimensions have a sign in Onshape (confirmed
  in the real API): the solver imposes `second − first = +value`. The builder
  now orders the two references by the seeds, so put the seed on the
  right side. A point at [0,0] is free and does not anchor: tie the sketch with
  `ext:origin` or `ext:<featureId>/<entity>`. After each extrude, check the count
  of cylinders and the volume on both sides.
- Reading by version with `linkDocumentId`: FeatureScript does not run (403). The
  bounding box comes from GET `boundingboxes` (get_bounding_box and
  describe). The face areas do not appear.
- `/m/` link with `microversionId`: tested only with mocks. If it gives 403 with
  `linkDocumentId`, tell the user and read the main workspace.
- `edit_sketch`: constraints created by `create_sketch` have no id. To
  replace an entity, remove it by id (the cascade takes its constraints) and
  add it again with new ids. If a reference is left hanging
  (`SKETCH_MISSING_LOCAL_REFERENCE`), pass the missing id in `removeIds`.
- `editar_documento` (description after the creation): tested only with mocks.
  Check the text in Onshape the first time.
- Constraint types: `VERTICAL`, `PARALLEL`, `PERPENDICULAR` and `EQUAL`
  between lines or circles were confirmed in the real API. `ANGLE` and
  `MIDPOINT` were corrected and proved only in the solver: check the result
  the first time. `ANGLE` follows the seeds; with `#variable`, the value is the
  angle between the start→end directions.
- Fillet, chamfer and offset_plane were validated in the real API. Pattern,
  revolve, thicken, shell and boolean were not yet: the first time, check the
  result with more care.
- The bbox and the lengths of circles in the `changes` block were corrected,
  but only with mocks. To really measure, use `get_bounding_box`.

## Final report

- Link of the new document.
- Table of differences of step 5.
- COTS parts listed.
- Total of API calls, split into reading of the source, writing and
  checking.
