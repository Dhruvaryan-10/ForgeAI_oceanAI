"""Command line entry point.

    python -m forgeai.cli intake   --brief "..." --docs DIR --out runs/NAME [--auto]
    python -m forgeai.cli generate --requirements runs/NAME/requirements.json --docs DIR [--out runs/NAME]
    python -m forgeai.cli chat     --agent runs/NAME/agent.yaml
    python -m forgeai.cli build    --brief "..." --docs DIR --out runs/NAME [--auto] [--max-iters 3]
                                   [--max-llm-calls N] [--fresh] [--n-evals 24]
    python -m forgeai.cli eval     --agent runs/NAME/agent.yaml --evals runs/NAME/evals.json [--split all]
    python -m forgeai.cli report   --run runs/NAME
    python -m forgeai.cli calibrate

Exit codes: 0 ok, 1 error, 2 intake BLOCKING (intake) or stopped early by the call budget (build).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import get_settings
from .generator import generate_agent
from .intake import AnswerFn, run_intake, unattended_answers
from .llm import LLM, LLMError, llm_for
from .runner import Agent, AgentReply
from .schemas import ClarifyingQuestion, Requirements


# ------------------------------------------------------------------ intake


def ask_on_terminal(q: ClarifyingQuestion) -> str:
    """Interactive answer_fn. Pressing Enter (or EOF) lets the model pick a default."""
    print(f"\n? {q.question}\n  (why: {q.why})")
    try:
        return input("> ").strip()
    except EOFError:
        return ""


def print_summary(reqs: Requirements, warnings: list[str], llm: LLM, out_file: Path) -> None:
    print(f"\n=== {reqs.agent_name} ===")
    print(f"Scope:    {reqs.scope}")
    print(f"Audience: {reqs.audience}")
    print(f"Tone:     {reqs.tone}")
    print("Must answer:")
    for topic in reqs.must_answer_topics:
        print(f"  + {topic}")
    print("Must refuse:")
    for topic in reqs.must_refuse_topics:
        print(f"  - {topic}")
    print("Capabilities needed:")
    for cap in reqs.needs_capabilities:
        print(f"  * {cap}")
    if reqs.groundability:
        print(f"\nGroundability: {reqs.groundability.summary}")
        for t in reqs.groundability.topics:
            print(f"  [{t.verdict:>11}] {t.score:.2f}  {t.topic}")
    if warnings:
        print(f"\nWarnings ({len(warnings)}):")
        for w in warnings:
            print(f"  ! {w}")
    print(f"\nLLM calls: {llm.calls} (~{llm.approx_tokens} tokens)")
    print(f"Wrote {out_file}  (approved=false; review it before the next stage)")


def cmd_intake(args: argparse.Namespace, llm: LLM | None) -> int:
    settings = get_settings()
    for problem in settings.problems():
        print(f"config warning: {problem}", file=sys.stderr)
    llm = llm or llm_for("gen", settings)
    answer_fn: AnswerFn = unattended_answers if args.auto else ask_on_terminal

    reqs, warnings = run_intake(args.brief, args.docs, llm, answer_fn, settings)

    out_dir = Path(args.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / "requirements.json"
    out_file.write_text(reqs.model_dump_json(indent=2), encoding="utf-8")
    (out_dir / "intake_warnings.json").write_text(json.dumps(warnings, indent=2), encoding="utf-8")
    print_summary(reqs, warnings, llm, out_file)
    return 2 if reqs.groundability and reqs.groundability.blocking else 0


# ------------------------------------------------------------------ generate


def cmd_generate(args: argparse.Namespace, llm: LLM | None) -> int:
    settings = get_settings()
    llm = llm or llm_for("gen", settings)
    req_path = Path(args.requirements)
    if not req_path.is_file():
        raise FileNotFoundError(f"requirements file not found: {req_path}")
    reqs = Requirements.model_validate_json(req_path.read_text(encoding="utf-8"))
    if reqs.groundability and reqs.groundability.blocking:
        print("warning: the groundability guard marked these requirements BLOCKING", file=sys.stderr)

    definition = generate_agent(reqs, args.docs, llm, settings)
    out_file = definition.save(Path(args.out or req_path.parent) / "agent.yaml")

    print(f"\n=== {definition.name} (v{definition.version}) ===")
    print("Tools:" if definition.tools else "Tools: none (documents only)")
    for tool in definition.tools:
        print(f"  * {tool.name}: {tool.reason}")
    r, d = definition.retrieval, definition.docs
    print(f"Retrieval: {r.method}, top_k={r.top_k}, min_score={r.min_score}, "
          f"chunk_size={d.chunk_size}, overlap={d.overlap}, heading_split={d.heading_split}")
    print("Generation log:")
    for entry in definition.generation_log:
        print(f"  [{entry.method:>7}] {entry.field}: {entry.note}")
    print(f"\nLLM calls: {llm.calls} (~{llm.approx_tokens} tokens)")
    print(f"Wrote {out_file}")
    return 0


# ------------------------------------------------------------------ chat


def print_reply(reply: AgentReply) -> None:
    tag = "refused" if reply.refused else f"confidence {reply.confidence}"
    print(f"\nagent ({tag})> {reply.answer}")
    for s in reply.sources:
        print(f"    source: {s.doc}: \"{s.quote}\"")
    for call in reply.tool_calls:
        first_line = call.result.splitlines()[0] if call.result else ""
        print(f"    tool: {call.name} {json.dumps(call.args)} -> {first_line[:100]}")
    for w in reply.warnings:
        print(f"    ! {w}")
    print(f"    ({reply.llm_calls} LLM calls)")


def cmd_chat(args: argparse.Namespace, llm: LLM | None) -> int:
    agent = Agent.load(args.agent, llm=llm)
    d = agent.definition
    print(f"Chatting with {d.name} v{d.version}. Commands: /sources /tools /quit")
    history: list[tuple[str, str]] = []
    while True:
        try:
            question = input("\nyou> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not question:
            continue
        if question == "/quit":
            return 0
        if question == "/tools":
            lines = [f"  * {t.name}: {t.reason}" for t in d.tools]
            print("\n".join(lines) or "  no tools: documents only")
            continue
        if question == "/sources":
            lines = [f"  {c.ref} ({s:.2f}): {' '.join(c.text.split())[:120]}" for c, s in agent.last_retrieved]
            print("\n".join(lines) or "  nothing retrieved yet")
            continue
        reply = agent.ask(question, history)
        print_reply(reply)
        history.append((question, reply.answer))


# ------------------------------------------------------------------ stage 3


def cmd_build(args: argparse.Namespace, llm: LLM | None) -> int:
    from .pipeline import build
    answer_fn: AnswerFn = unattended_answers if args.auto else ask_on_terminal
    report, code = build(args.brief, args.docs, args.out, max_iters=args.max_iters,
                         max_llm_calls=args.max_llm_calls, fresh=args.fresh, n_evals=args.n_evals,
                         answer_fn=answer_fn, gen_llm=llm, judge_llm=llm)
    print(f"\nReport: {report}")
    if code == 2:
        print("Build stopped early (LLM call budget); the report covers what was completed.")
    elif code == 1:
        print("A stage failed; see the report and build_log.json.", file=sys.stderr)
    return code


def cmd_eval(args: argparse.Namespace, llm: LLM | None) -> int:
    from .agent_def import AgentDefinition
    from .evals import EvalSet, split_train_holdout
    from .judge import run_evals
    settings = get_settings()
    definition = AgentDefinition.load(args.agent)
    eval_set = EvalSet.load(args.evals)
    train, holdout = split_train_holdout(eval_set.cases, settings.seed)
    cases = {"all": eval_set.cases, "train": train, "holdout": holdout}[args.split]
    gen = llm or llm_for("gen", settings)
    judge = llm or llm_for("judge", settings)
    run = run_evals(definition, cases, gen, judge, split=args.split, settings=settings, progress=print)
    out = Path(args.evals).parent / f"eval_v{definition.version}_{args.split}.json"
    out.write_text(run.model_dump_json(indent=2), encoding="utf-8")
    print(f"\n{definition.name} v{definition.version} on {args.split}: {run.passed}/{len(run.results)} passed")
    for category, row in run.per_category().items():
        print(f"  {category:<13} {int(row['passed'])}/{int(row['total'])}")
    for failure_type, results in run.failures_by_type().items():
        print(f"  {failure_type}: {', '.join(r.case.id for r in results)}")
    print(f"Wrote {out}")
    return 0


def cmd_report(args: argparse.Namespace, llm: LLM | None) -> int:
    from .report import write_report
    print(f"Wrote {write_report(args.run)}")
    return 0


def cmd_calibrate(args: argparse.Namespace, llm: LLM | None) -> int:
    from .judge import calibrate
    settings = get_settings()
    result = calibrate(llm or llm_for("judge", settings), settings=settings)
    print(f"Judge agreement: {result.agreed}/{result.n} ({result.llm_used} cases used the LLM judge)")
    for d in result.disagreements:
        print(f"  {d['id']}: label {d['label']}, judged {d['judged']} - {d['note']}")
    return 0


# ------------------------------------------------------------------ parser


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="forgeai", description="ForgeAI tools")
    sub = parser.add_subparsers(dest="command", required=True)
    intake = sub.add_parser("intake", help="interview + draft requirements + groundability check")
    intake.add_argument("--brief", required=True, help="one-paragraph description of the agent")
    intake.add_argument("--docs", required=True, help="folder of pdf/txt/md/csv documents")
    intake.add_argument("--out", required=True, help="run folder, e.g. runs/hr_demo")
    intake.add_argument("--auto", action="store_true",
                        help="unattended: skip answering questions, the model picks defaults")
    gen = sub.add_parser("generate", help="build agent.yaml from requirements.json")
    gen.add_argument("--requirements", required=True, help="path to requirements.json")
    gen.add_argument("--docs", required=True, help="folder of documents the agent answers from")
    gen.add_argument("--out", help="folder for agent.yaml (default: next to requirements.json)")
    chat = sub.add_parser("chat", help="talk to a generated agent")
    chat.add_argument("--agent", required=True, help="path to agent.yaml")

    build = sub.add_parser("build", help="full pipeline: intake -> agent -> evals -> optimize -> report")
    build.add_argument("--brief", required=True)
    build.add_argument("--docs", required=True)
    build.add_argument("--out", required=True, help="run folder, e.g. runs/hr_build")
    build.add_argument("--auto", action="store_true", help="unattended: skip clarifying questions")
    build.add_argument("--max-iters", type=int, default=3, help="optimizer iterations (default 3)")
    build.add_argument("--max-llm-calls", type=int, default=None, help="stop gracefully after N LLM calls")
    build.add_argument("--fresh", action="store_true", help="delete earlier artifacts in --out and start over")
    build.add_argument("--n-evals", type=int, default=24, help="eval cases to generate (default 24)")

    ev = sub.add_parser("eval", help="run an eval set against an agent and judge the replies")
    ev.add_argument("--agent", required=True)
    ev.add_argument("--evals", required=True)
    ev.add_argument("--split", choices=["all", "train", "holdout"], default="all")

    rep = sub.add_parser("report", help="rebuild report.md from a run folder's artifacts")
    rep.add_argument("--run", required=True)

    sub.add_parser("calibrate", help="judge agreement with the hand-labelled calibration set")
    return parser


def main(argv: list[str] | None = None, llm: LLM | None = None) -> int:
    """`llm` can be injected (tests); otherwise it is built from environment settings."""
    for stream in (sys.stdout, sys.stderr):
        # Windows consoles (cp1252) can't print every character models emit, e.g. U+2011.
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
    args = build_parser().parse_args(argv)
    command = {"intake": cmd_intake, "generate": cmd_generate, "chat": cmd_chat, "build": cmd_build,
               "eval": cmd_eval, "report": cmd_report, "calibrate": cmd_calibrate}[args.command]
    try:
        return command(args, llm)
    except (FileNotFoundError, NotADirectoryError, ValueError, LLMError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
