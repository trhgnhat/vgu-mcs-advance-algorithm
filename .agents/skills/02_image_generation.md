# Documentation Image Generation

Read this convention after `README.md`, the Stage 00 repository rules, the
active-stage specification, and `00_convention.md`. Use it when adding or
updating a diagram under `docs/images/`.

## Purpose

Create deterministic, repository-owned SVG diagrams that make a stage's
mathematical example easier to trace without replacing its exact data,
pseudocode, proof, or tests.

## Inputs

Before drawing, inspect:

1. The active-stage fixture or example data.
2. The expected flow, path, cut, cost, or error described by the stage.
3. An existing repository image whose visual style should be preserved.
4. The Markdown location where the image will be embedded.

Do not infer values from appearance alone. Derive every label from the stage
contract, fixture, or verified implementation result.

## File and Embedding Conventions

- Store images as `docs/images/stage_NN_<topic>.svg`.
- Embed them with a relative Markdown path:

  ```markdown
  ![Short description of the demonstrated concept](images/stage_NN_<topic>.svg)
  ```

- Use an SVG `viewBox` and explicit width and height.
- Include `role="img"`, `<title>`, and `<desc>` for accessibility.
- Keep SVGs self-contained: no external fonts, scripts, remote images, or
  generated temporary paths.
- Use plain SVG elements and CSS so the image renders in browsers, GitHub, and
  the editor without a build step.

## Repository Visual Style

When matching `docs/images/stage_01_example_networks.svg`, reuse its visual
language unless the active stage requires another encoding:

- Background: `#f4f7fb`.
- White rounded panels with `#cbd5e1` borders.
- System UI sans-serif fonts and dark text `#172033`.
- Supply/source nodes: pale green with `#2f855a` border.
- Demand/sink nodes: pale orange with `#c05621` border.
- Transit/internal nodes: pale blue with `#2563eb` border.
- Normal directed edges: blue `#2563eb`.
- Inactive or unused edges: muted slate `#94a3b8`.
- Correct summaries: pale green cards.
- Errors or invalid states: red text only when the diagram actually depicts a
  rejected condition.

Use one additional accent color only when it has a precise meaning. For
example, Stage 2 uses orange for the second augmentation and a dashed orange
arc for reverse-residual cancellation. Include a compact legend whenever color
or line style carries algorithmic meaning.

## Diagram Procedure

1. Choose one teaching claim, such as reverse-edge rerouting or conservation.
2. Sketch the smallest number of panels needed to show the state transition.
3. Place nodes first, keeping labels inside their circles.
4. Draw every directed edge with an arrow marker.
5. Keep parallel, opposite, original, and residual edges visually distinct.
6. Label quantities with their meaning, such as `flow 1 / cap 1`; do not use
   unexplained numbers.
7. Add a short summary card containing the independently known result.
8. Compare every node, edge, direction, flow, capacity, cost, path, and cut
   against the fixture and stage document.
9. Embed the SVG near the text it illustrates and explain the visual encoding
   in one or two sentences.

## Stage 2 Example

For the rerouting fixture:

- Panel 1 shows DFS path `sa forward -> ab forward -> bt forward`.
- Panel 2 shows `sb forward -> ab reverse -> at forward`.
- The reverse residual arc points from `b` to `a`.
- The final original flow on `ab` is zero.
- The final flow value and cut capacity are both two.

The reverse arc must be described as cancellation of original edge `ab`, not
as a new physical edge or as the original opposite-direction edge.

## Verification

Before handoff:

1. Parse the SVG as XML.
2. Confirm every Markdown image path exists relative to its document.
3. Inspect the rendered image for clipped text, overlapping labels, incorrect
   arrow directions, and unreadable contrast.
4. Run `git diff --check`.
5. Run application tests only when code or tested behavior changed; for a
   documentation-only image change, report documentation checks instead of
   inventing application-test evidence.

## Guardrails

- Do not download images, papers, datasets, icons, or fonts.
- Do not use a diagram to introduce a new contract or unsupported claim.
- Do not hide mathematical distinctions for visual simplicity.
- Do not overwrite an existing image unless the task explicitly updates it.
- Preserve source attribution and distinguish lecture-derived concepts from
  repository-specific fixture values and visual choices.
