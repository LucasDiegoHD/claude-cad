**English** | [Português](ROADMAP.pt-BR.md)

# Roadmap

Source: open items of `BUGS.md`, plus speed, an audit and the "modeling chat"
feature. The state of each item is in `PROGRESS.md`.

## Items of BUGS.md

| Id | Item | Ready when |
|----|------|------------|
| R1 | Sign of point-to-point dimensions | A real test shows the solved side; builder fixed or combination refused with a message; skill updated |
| R2 | FeatureScript in version mode | describe in version mode shows the bbox (through GET boundingboxes) |
| R3 | The v9 field at fault | Reclassified: both fields stay removed, without more research |
| R4 | Builders without a real test | thicken/pattern without empty query fields; BUGS lists what was really validated |
| R5 | Constraint types | Each type "confirmed" or "refused with a message" |
| R6 | search_documents and the limit of 20 | No GET goes out with limit > 20 |
| R7 | Reading /m/ | Reading tools accept microversionId (mock) |
| R8 | copiar_documento without a real test | Test steps and the hypothesis for the 403 documented |
| R9 | Edit the description | Tool editar_documento with tests |
| R10 | Cached schema | Documented in the README |
| R11 | Lint in server.py | 3 ruff warnings solved |
| R12 | Modeling chat | Skill modelar-peca with a mandatory stop for approval, frontmatter test |

## Speed

| Id | Item | Ready when |
|----|------|------------|
| S1 | Parallel snapshots | bodydetails + massproperties run together (test with Event) |
| S2 | Fewer requests | An empty Part Studio skips the massproperties before the change |
| S3 | 429 / Retry-After | GET tries again once; POST never |

## Audit

| Id | Item | Ready when |
|----|------|------------|
| A1 | Audit of the plugin | AUDIT.md committed; high findings (up to 5) fixed with a test |
