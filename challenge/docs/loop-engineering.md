# Loop engineering and this prototype

Written after the mentor's reply in discussion #6 ("SI is just the US way of calling AI. Loop Engineering is a well-defined industrial terminology"). Plain language. Pages were read on 3 Dec 2026 (IST) unless marked.

## What the sources say

| Source (date) | What it says, in short |
|---|---|
| [IBM, "What is loop engineering?"](https://www.ibm.com/think/topics/loop-engineering) (published 17 Jul 2026) | Designing agentic workflows ("loops") that iteratively guide AI agents toward a user-defined goal with minimal human intervention. Stages: goal, action, observation, adjustment. A goal needs clear, verifiable stopping criteria. Loops should be bounded. A separate checker usually beats the agent checking itself (maker/checker). Humans stay responsible: it warns about unverified code, "comprehension debt" (more code than people understand) and "cognitive surrender". |
| [Anthropic, "Building effective agents"](https://www.anthropic.com/engineering/building-effective-agents) (19 Dec 2024; the page itself says some tooling in it has since changed) | Separates *workflows* (LLMs and tools run through predefined code paths) from *agents* (the model directs its own process). Describes an "evaluator-optimizer" workflow: one call generates, another evaluates and gives feedback in a loop. Agents should get "ground truth" from the environment at each step, may pause for human feedback at checkpoints, and usually have stopping conditions such as a maximum number of iterations. Advice: use the simplest solution that works. |
| [Anthropic/Claude, "Getting started with loops"](https://claude.com/resources/articles/getting-started-with-loops) (undated page) | A loop is an agent repeating cycles of work until a stop condition is met. Goal-based loops stop when the goal is met or a turn cap is hit ("stop after 5 tries"); deterministic criteria (tests passed, score thresholds) work best. Use a second reviewer with fresh context. |
| [AWS Prescriptive Guidance, "Evaluator reflect-refine loop patterns"](https://docs.aws.amazon.com/prescriptive-guidance/latest/agentic-ai-patterns/evaluator-reflect-refine-loop-patterns.html) (undated page) | A feedback control loop evaluates output against criteria and adjusts. In the evaluator version a generator drafts, an evaluator checks against a rubric, and it repeats until the criteria are met, the result is approved, or a retry limit is reached. Related CI/CD pattern: failed validation triggers remediation or escalation, with a timeout. |
| [DeepLearning.AI, "Loop Engineering with LangChain Deep Agents"](https://www.deeplearning.ai/courses/loop-engineering-with-langchain-deep-agents) (page updated 25 Nov 2026) | Course framework with four loops around an agent: agent, verification, event-driven and hill-climbing. The verification loop is an evaluator checking output against explicit criteria and sending feedback for another attempt. (I read the course description, not the lessons.) |
| [László Nemes, "Loop engineering is a control problem"](https://laszlonemes.com/blog/loop-engineering) (20 Sep 2026) | Argues it is control engineering: set point, sensor, error, controller, actuator. It works where the end state is measurable, steps are small and reversible and a human stays on the loop. "If the sensor and the actuator are the same model, you aren't measuring." Calls a self-grading loop with a string-match stop an "evaluation gaming" risk. |

One hop of citations: Nemes builds on Kyle Mistele's AI Engineer World's Fair 2026 talk ("Loop Engineering from First Principles") and Geoffrey Huntley's original "Ralph" loop (July 2025, a bash `while` loop re-running an agent). I did not read either; I only know them through Nemes' write-up.

What the sources agree on: a loop has an explicit, checkable goal; something independent of the generator checks the result; the loop is bounded; failures feed back as information; and humans stay in charge. "SI loop" in the idea text reads as this idea. The lab has not published its own definition, so this is my reading.

## Mapping to this pipeline

| Loop-engineering idea | In this prototype | Where |
|---|---|---|
| Goal with a verifiable stop condition | "No error from any sensor" and a solvable game | `verify.py`, `loop.py` |
| Action | A generator drafts a world spec; a repairer edits it | `generate.py`, `repair.py` |
| Observation | Seven deterministic sensors (layout, collision, BFS playability, anti-trap, content safety, provenance, visual palette) produce structured diagnostics | `verify.py` |
| Adjustment | The repairer sees only the diagnostics and fixes the most basic failure family first | `repair.py` |
| Bounded | At most 5 verify rounds; also stops early if the repairer changes nothing | `loop.py` |
| Independent checker (maker/checker) | The sensors never ask the generator; the exporter re-verifies again | `verify.py`, `export.py` |
| Guardrail / hook before the loop | Positive-memory check (rules in a JSON file, with a moderator-escalation level) runs first, on every input's text, including descriptions of images, video and narration | `guardrail.py`, `loop.py` |
| Human in the loop / handoff | A memory escalated to a moderator waits for a person; a loop that does not converge escalates instead of shipping; the participant adopts or rejects each system addition | `loop.py`, `__main__.py` |
| Memory ("spine") | A per-run attempt log (`--log`, JSON lines) and the `dropped` list in the spec | `loop.py` |
| What is measured | Attempts to converge, error codes per attempt, fidelity (concrete memory nouns present or reported dropped), guardrail precision/recall on a small self-made set, test counts | `results/`, `docs`, tests |

## Where it fits and where it does not (honestly)

- **Shape fits.** Goal, action, observation, adjustment, a cap, an independent checker and a human handoff are all there.
- **The actor is not an AI agent by default.** The default generator and repairer are hand-written rules, so this is closer to Anthropic's "workflow" (predefined code paths) than to an agent that directs itself. A model can be plugged in (`SAUDADE_LLM_CMD`), and its output goes through the same sensors, but that hook has only been tested with a fake command.
- **The checker is deterministic, which the sources favour** where criteria can be written as code. It cannot judge things such as whether a world feels like the person's memory; the only proxy is the fidelity check, and that depends on a simple noun extractor.
- **Parts of the concept are not covered:** scheduling and event triggers, subagents, context engineering, tool access through MCP, worktrees, and DeepLearning.AI's hill-climbing loop (learning from many past runs). The loop does not learn across runs.
- **The cap of 5 is a design choice**, not something the sources prescribe. Anthropic's example uses "stop after 5 tries" only as an illustration.
- **Human review on the verified game itself** is limited to adopt/reject of listed elements. There is no reviewer UI and no study with real participants.

## Round 3: the participant inside the loop (6 Dec 2026)

The first version's loop fixed problems for the computer (overlaps, blocked doors). The workshop page adds two places
where the **person** is the sensor, because only they know what their place looked like:

| Step | Actor (may be a model) | Independent check | Human step |
|---|---|---|---|
| Photo -> items | free vision model lists items (`providers.describe_image`) | guardrail on every item | participant ticks, fixes and adds items before anything is built |
| Change in plain words | free text model or rules propose ONE edit (`edits.interpret`) | `edits.validate`: only the four allowed edits, only things the participant named, only words they typed; then the same verify/repair loop (cap 5) | participant sees the new world and can change it again; if the loop fails the old world stays |

This is closer to the "maker/checker" pattern: the model is a maker whose output is never trusted directly. In the
real gemma3 test the checks caught every wrong model edit we saw (moving an object nobody mentioned, swapping target
and place). Still not covered: learning across runs, scheduling, and any check of whether the world *feels* like the
memory; that judgement stays with the participant.
