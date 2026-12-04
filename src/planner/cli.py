"""Small command-line helpers for exercising the service by hand."""

from __future__ import annotations

import argparse
import json
import sys

from planner.agent import Agent
from planner.api import Container
from planner.evaluation import evaluate, load_golden
from planner.identity import default_directory
from planner.llm import FakeLLM, default_llm
from planner.rag import Retriever, default_documents


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="planner")
    subparsers = parser.add_subparsers(dest="command", required=True)

    token = subparsers.add_parser("token", help="issue a bearer token for a directory user")
    token.add_argument("--user", required=True)
    token.add_argument("--ttl", type=int, default=3600)

    subparsers.add_parser("users", help="list directory users and their scopes")

    run_eval = subparsers.add_parser("eval", help="run the offline evaluation harness")
    run_eval.add_argument(
        "--gate", action="store_true", help="exit non-zero when a metric falls below threshold"
    )
    run_eval.add_argument("--json", action="store_true", help="emit the report as JSON")
    run_eval.add_argument(
        "--offline", action="store_true", help="force the deterministic offline model"
    )
    run_eval.add_argument("-k", type=int, default=3, help="retrieval cut-off")

    args = parser.parse_args(argv)
    directory = default_directory()

    if args.command == "token":
        print(directory.issue(args.user, ttl_seconds=args.ttl))
        return 0

    if args.command == "users":
        for user_id in sorted(directory._users):
            identity = directory.lookup(user_id)
            print(
                json.dumps(
                    {
                        "user_id": user_id,
                        "roles": sorted(identity.roles),
                        "regions": sorted(identity.regions),
                        "department": identity.department,
                        "can_edit": identity.can_edit,
                    }
                )
            )
        return 0

    container = Container(llm=FakeLLM() if args.offline else default_llm())
    agent = Agent(container.agent.llm, container.executor, container.audit)
    retriever = Retriever(default_documents())
    records = load_golden()

    report = evaluate(records, agent, retriever, directory, k=args.k)

    if args.json:
        print(json.dumps(report.as_dict(), indent=2))
    else:
        print(report.render())

    if args.gate and not report.passed:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
