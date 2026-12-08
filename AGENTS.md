# AtelIer — Codex project instructions

## Priority
- Follow the user's latest explicit instruction over repository conventions and agent assumptions.
- Work autonomously on reversible engineering tasks. Do not ask for approval for routine investigation, tests, refactors local to the fix, or changes on the current task branch.
- Do not claim a change works until the relevant tests or executable workflow have actually run and their result has been inspected.
- Never conceal uncertainty, skipped checks, failures, or incomplete output.

## Work loop
1. Read the current issue, branch state, recent changes, and the smallest relevant code path.
2. Reproduce the defect or write a failing regression test before changing behavior.
3. Make the smallest complete fix. Avoid unrelated refactors and speculative features.
4. Run focused tests first, then the relevant broader test suite. Inspect the diff after editing.
5. Record exact test results and remaining limitations. Keep incomplete drawing output explicitly marked incomplete.
6. Continue to the next independent P0/P1 task without waiting for user confirmation.

## AtelIer quality rules
- A generated image is not a completed image. Completion requires all required phases to execute and their required inspections to pass.
- An inspection error, missing dependency, unreadable result, or unverified check is never a pass.
- A failed phase may retry only through a defined, bounded repair path. If no valid repair path remains, stop and save as incomplete; never silently advance.
- Preserve user-requested content. Do not add prompt details, attributes, or style preferences that the user did not request.
- Destructive image operations require before/after comparison and preservation of protected regions.
- Human UI operations and AI structured tools should share the same underlying implementation and validation contract.
- A fix is not done until it is in a published Release. Code merged to main without a Release does not count as fixed. Tags, the VERSION file, the changelog, and the Release number must agree, and the Release must carry a runnable artifact (the installer form is the default distribution).

## AtelIer drawing design (the user's design; do not redesign)
- Image generation is used once, for the base image only. Every phase after that draws with tools; no phase regenerates or overpaints its way to a result.
- The rough sketch is the phase that draws what goes where (composition), in pencil strokes. A picture extracted from the base image is not a rough sketch, and must not be what inspections measure or what later phases build on.
- The atari phase draws the reference axes. Line art expresses the subject in lines, drawn with the pen; it is not contour extraction. Cleanup keeps only the necessary lines, drawn with the G-pen.
- Each phase keeps its work on its own layer; display is the composite, and a repair touches only that phase's layer. Erasing removes from the layer so what is below shows through.
- Default tools per phase: rough = pencil, line art = pen, cleanup = G-pen. Lines are drawn one stroke at a time, in order. No fades.

## Git workflow
- Continue on the existing task branch unless it is unavailable or conflicts with the user's work.
- Do not rewrite history, force-push, merge, release, publish, or change production settings without explicit authorization.
- Keep commits focused. Do not create a PR just to report progress.
- Prefer targeted CI workflows; avoid unnecessary Actions runs.

## Skills
- Use relevant skills under `.agents/skills/` when their descriptions match the task.
- Claude-specific hooks and commands under `.claude/` are not automatically executable by Codex. Port their behavior to Codex-compatible instructions or scripts before relying on them.
