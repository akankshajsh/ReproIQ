import argparse
import json
import sys
from .engine import WORKFLOWS, run

def main():
    parser = argparse.ArgumentParser(description="Run isolated shop experiments.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("describe")
    execute = sub.add_parser("run")
    execute.add_argument("workflow", choices=sorted(WORKFLOWS))
    execute.add_argument("--config", default="{}", help="JSON object of overrides")
    args = parser.parse_args()
    if args.command == "describe":
        print(json.dumps({k: {"settings": v[1], "checks": sorted(run(k)["checks"])}
                          for k, v in WORKFLOWS.items()}, indent=2))
        return 0
    try:
        result = run(args.workflow, json.loads(args.config))
    except (ValueError, TypeError) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    return 0  # Business invariant failure is reported in checks, not as runner failure.

if __name__ == "__main__":
    sys.exit(main())
