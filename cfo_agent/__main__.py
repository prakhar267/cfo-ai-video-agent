"""CLI.

  python -m cfo_agent seed                         # (re)build the synthetic 8-year warehouse
  python -m cfo_agent report --period FY2027-Q1    # quarterly video vs last quarter
  python -m cfo_agent report --grain month --basis yoy
  python -m cfo_agent report --period 2026-11 --company A
  python -m cfo_agent ask "Why did operating expenses rise last quarter?"
  python -m cfo_agent serve                        # web app + API on :8000
"""
from __future__ import annotations

import argparse
import json
import sys


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(prog="cfo_agent", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("seed")
    s.add_argument("--db", default=None)
    r = sub.add_parser("report", help="generate a video report")
    r.add_argument("--period", default=None, help="2026-11 | FY2027-Q1 | FY2026 | FY2027-YTD (default: latest complete)")
    r.add_argument("--grain", default="quarter", choices=["month", "quarter", "fy", "ytd"])
    r.add_argument("--basis", default="prior", choices=["prior", "yoy"])
    r.add_argument("--company", default=None)
    r.add_argument("--no-llm", action="store_true")
    r.add_argument("--tts", default=None, choices=["kokoro", "say", "espeak", "silent"])
    r.add_argument("--narrator", default=None, help="english (Kokoro af_heart, default) | indian_english | hindi")
    sub.add_parser("avatar-setup", help="download the free MuseTalk lip-sync models (about 4 GB, once) for the talking presenter badge")
    a = sub.add_parser("ask", help="ask the CFO chat agent a question")
    a.add_argument("question")
    v = sub.add_parser("serve")
    v.add_argument("--port", type=int, default=8000)
    v.add_argument("--host", default="127.0.0.1")
    args = ap.parse_args(argv)

    if args.cmd == "seed":
        from pathlib import Path

        from cfo_agent.data.synthetic import build
        from cfo_agent.warehouse import DEFAULT_DB
        print(build(Path(args.db) if args.db else DEFAULT_DB))
    elif args.cmd == "report":
        from cfo_agent.report import generate

        def prog(f, msg):
            print(f"\r[{f * 100:5.1f}%] {msg:60s}", end="", file=sys.stderr, flush=True)
        meta = generate(args.period, args.grain, args.basis, args.company, polish=False if args.no_llm else None,
                        tts_provider=args.tts, progress=prog, narrator=args.narrator)
        print(file=sys.stderr)
        print(json.dumps(meta, indent=1))
    elif args.cmd == "avatar-setup":
        from cfo_agent.video import musetalk
        musetalk.download(log=lambda m: print(m, file=sys.stderr, flush=True))
        print("MuseTalk weights ready:", musetalk.ROOT)
    elif args.cmd == "ask":
        from cfo_agent.chat import answer
        res = answer([{"role": "user", "content": args.question}])
        print(res["reply"])
        print(f"\n[mode: {res['mode']}; tools: {', '.join(t['name'] for t in res['tool_calls'])}]", file=sys.stderr)
    elif args.cmd == "serve":
        import uvicorn
        uvicorn.run("cfo_agent.api:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()
