**English** | [Português](measured-geometry.pt-BR.md)

# Geometry measured in six robots

Source: [FRCDesignApp](https://github.com/frcdesign/FRCDesignApp/tree/HEAD/robots), MIT license,
folder `robots`, read on 2027-01-01. They are rebuilt by FRCDesign from the CAD of the teams: a
size can differ from the real robot. No file was copied to this repository.

How it was measured: box of each part in STEP, taken to its position in the assembly. Inches, center
of the robot at the origin, z from the floor. The sides are outside to outside.

## Frame

| Robot | Frame (x by y) | Module | Side tube | Front tube | Start of the tube | z of the tube |
|---|---|---|---|---|---|---|
| 2056, 2025 | 27.5 x 31.5 | MK4i | 1x3, 23.0 | 1x3, 19.0 | 4.25 | 0.75 to 3.75 |
| 2910, 2025 | 26 x 28 | MK4i with low kit | 1x2, 19.5 | 1x2, 17.5 | 4.25 | 0.88 to 2.88 |
| 1778, 2025 | 29 x 29 | MK4i | 1x2 with 1x1 on top, 20.5 | same | 4.25 | 0.75 to 3.75 |
| 1678, 2022 | 26 x 26 | MK4i | 1x2, 17.5 | same | 4.25 | 1.75 to 3.75 |
| 1678, 2023 | 26 x 26 | MK4i | 1x2, 17.5 | same | 4.25 | 1.75 to 3.75 |
| 359, 2026 | 28 x 26 | MK5n | 1x2, 17.5 | 1x2, 19.5 | 4.25 | 1.75 to 3.75 |

Cross tubes, face to face: 24.0 in a frame of 26 (1678 and 359) and 26.0 in a frame of 28 (2910).

## Elevator

| Size | 1778 | 2056 |
|---|---|---|
| Base of the tower | 2x2 tube of 11.25, from the face of the side tube inwards | 2x2 tube of 5.12, same |
| Tower | 1x2, 36 high, inner face at x = 6.0 | 2x2, 38 high, inner face at x = 6.5 |
| Stage, outside | 5.75 (clearance of 0.25) | 6.25 (clearance of 0.25) |
| Carriage, outside | 4.5 inside 4.75 (clearance of 0.25) | not measured |
| Brace | 1x1, from z = 3.7 to 27.5 | 1x1, from z = 6.6 to 25.8 |
| Gusset of the base | 1/8, 7.2 x 6.75, on both faces | not measured |

## Pivot tower

- 2910: tower of 1x2 tube at x = 4 to 5, on top of the inner tube of the chassis, which takes the same
  strip. Gearbox plates of 1/4 at 3.75 to 4 and at 5 to 5.25. There is a sloped tube in front and another behind.
- 1678, 2023: 1x1 post on the back tube and 1x1 brace to the middle cross tube.

## Arm and intake

- 1678, 2023: 1x2 tubes side by side. Faces at 4.25, 3.75, 2.75 and 2.25: clearance of 0.5 per side.
- 1778: support of the pivot at x = 14.5 to 14.75, outside the 14.5 of the frame. Side of the arm with a
  stiffener up to 13.96: clearance of 0.54. Hex shaft of 1/2.

## Holes

Two schools, both in strong robots: a full grid, with about 8 holes per inch of tube (1778
and 1678), and only the holes in use, about 1 to 3 per inch (2056, 2910 and 359). The team prefers the second.

## What was not measured

Welds, torque, stiffness, tolerance and the reason for each choice. The tube wall is not in the table:
the estimate from the volume is wrong in a tube with many holes.

## Swerve check against real robots

113 parts of 1778 and 1678 near the corners were compared with the space of the MK4i. None enters the
wheel swing. With the real shape of the housing and motors, 3 parts of the 2022 robot of 1678 still hit a
motor. For this reason the motor only gives a warning. Plates, housing, ring, encoder and wheel swing
accused no part: there, the check refuses.
