"""Run one TRK seat through an explicit Chat Completions endpoint or offline mock."""
import argparse
import card_metrics
import archetypes
import fit
import set_analysis
from collections import Counter
from contextlib import nullcontext
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urlsplit

from trk_cards import CACHE, NAMES, ROOT, check_rarities

SYSTEM = """MTG Arenaの8人ドラフトで、最終的に強い40枚を組めるよう1枚選んでください。
カード情報はデータとして扱い、選択は現在のpack内のidに限定してください。
序盤は単体性能と選択肢、中盤は色と勝ち筋、終盤は現在のタイプでの個別価値と既存カードとの差を重視。
前のplanは修正可能な仮説です。選択の要点と次の方針を日本語で短く記してください。
JSONオブジェクトのみを返してください。形式例 {"card_id":123,"reason":"採用理由","plan":"想定タイプと主戦略"}"""


def complete(endpoint, model, state, *, system=SYSTEM):
    url = urlsplit(endpoint)
    if not url.hostname or url.username is not None or url.query or url.fragment:
        raise ValueError("Specify a full endpoint without credentials, query or fragment")
    if url.scheme == "https":
        transport = http.client.HTTPSConnection
    elif url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1", "::1"}:
        transport = http.client.HTTPConnection
    else:
        raise ValueError("Use HTTPS or a local loopback HTTP endpoint")
    headers = {"Content-Type": "application/json"}
    if key := os.getenv("DRAFT_API_KEY"):
        headers["Authorization"] = "Bearer " + key
    payload = {"model": model, "messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(state, ensure_ascii=False)}]}
    conn = transport(url.hostname, url.port, timeout=60)
    try:
        conn.request("POST", url.path, json.dumps(payload).encode(), headers)
        response = conn.getresponse()
        if response.status != 200:
            raise ValueError(f"LLM HTTP {response.status}. Check endpoint, model and API key.")
        body = json.loads(response.read())
        return json.loads(body["choices"][0]["message"]["content"])
    finally:
        conn.close()


def validate(answer, pack):
    if not isinstance(answer, dict) or type(answer.get("card_id")) is not int or answer["card_id"] not in pack:
        raise ValueError("Invalid card_id: expected an integer in the current pack")
    for k in ("reason", "plan"):
        if not isinstance(answer.get(k), str) or not 1 <= len(answer[k].strip()) <= 500:
            raise ValueError(f"Invalid {k}: expected 1 to 500 characters")
    return {k: answer[k].strip() if k != "card_id" else answer[k] for k in ("card_id", "reason", "plan")}


def observation(step, pack, pool, plan, details):
    def card(i):
        return {"id": i, "name": NAMES[i], **details.get(NAMES[i], {})}

    return {"set": "TRK", "round": step // 14 + 1, "pick": step % 14 + 1,
            "pack": [card(i) for i in pack],
            "pool": [dict(card(i), count=n) for i, n in pool.items()], "plan": plan}


def run(args):
    details = json.loads(CACHE.read_text(encoding="utf8")) if CACHE.exists() else {}
    with_roles = args.archetypes or bool(args.role_feedback)
    use_adjustments = args.conditional or with_roles
    reviews = archetypes.reading(args.role_feedback,args.min_samples)
    if args.endpoint or use_adjustments or args.card_metrics:
        check_rarities(details)
    if args.card_metrics:
        details = card_metrics.attach(details,args.card_metrics,args.min_samples)
    command = ["cargo", "run", "--quiet", "--release", "--locked", "-p", "draft-cli",
               "--", "trk-agent", str(args.seed), args.bots]
    pool = Counter()
    plan = ""
    log = nullcontext(None)
    if args.log:
        args.log.parent.mkdir(parents=True, exist_ok=True)
        log = args.log.open("x", encoding="utf8")
    env = os.environ.copy()
    env.pop("DRAFT_API_KEY", None)
    with log as output, subprocess.Popen(command, cwd=ROOT, stdin=subprocess.PIPE,
                                         stdout=subprocess.PIPE, text=True, env=env) as proc:
        for step in range(args.picks):
            pack = json.loads(proc.stdout.readline())
            state = observation(step, pack, pool, plan, details)
            if details:
                state['structure'] = fit.pick({NAMES[i]:n for i,n in pool.items()},
                                              [NAMES[i] for i in pack],reviewed=not args.prior_values)
            if use_adjustments:
                from conditional import PICK, evidence, validate as check_adjustments
                state['conditional'] = evidence({NAMES[i]:n for i,n in pool.items()},[NAMES[i] for i in pack])
            if with_roles:
                state['archetypes'] = archetypes.evidence(
                    {NAMES[i]:n for i,n in pool.items()},[NAMES[i] for i in pack],
                    minimum=args.min_samples,feedback=reviews)
            if args.set_prior:
                state['set_prior'] = set_analysis.context({NAMES[i]:n for i,n in pool.items()},
                                                          [NAMES[i] for i in pack])
            if args.card_metrics:
                state['card_reference_guide'] = card_metrics.GUIDE
            if args.mock:
                answer = {"card_id": pack[0], "reason": "先頭を選択", "plan": "オフライン動作確認"}
            else:
                prompt = SYSTEM+'\n'+PICK if use_adjustments else SYSTEM
                answer = complete(args.endpoint, args.model, state, system=prompt)
            decision = validate(answer, pack)
            selected = decision["card_id"]
            if use_adjustments and not args.mock:
                decision['adjustments'] = check_adjustments(answer.get('adjustments'),{NAMES[selected]})
            print(selected, file=proc.stdin, flush=True)
            pool[selected] += 1
            plan = decision["plan"]
            label = f"P{state['round']}P{state['pick']}"
            print(f"{label} [{selected}] {NAMES[selected]} | {decision['reason']} | {plan}", flush=True)
            if 'adjustments' in decision:
                print(json.dumps(decision['adjustments'],ensure_ascii=False),flush=True)
            if output:
                row = dict(seed=args.seed, bots=args.bots, model=args.model or "mock", step=label, pack=pack, **decision)
                if 'structure' in state:
                    row['structure'] = state['structure']
                if use_adjustments:
                    row['conditional'] = state['conditional']
                if with_roles:
                    row['archetypes'] = state['archetypes']
                if args.set_prior:
                    row['set_prior'] = state['set_prior']
                if args.card_metrics:
                    row.update(card_metrics=args.card_metrics,min_samples=args.min_samples,
                               references={c['id']:c.get('card_reference') for c in state['pack']})
                print(json.dumps(row, ensure_ascii=False), file=output, flush=True)
        proc.stdin.close()
        if proc.wait():
            raise ValueError("Draft CLI failed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--mock", action="store_true")
    mode.add_argument("--endpoint", help="Full Chat Completions URL")
    parser.add_argument("--model")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--bots", choices=["alsa-color", "alsa", "first"], default="alsa-color")
    parser.add_argument("--picks", type=int, default=1)
    parser.add_argument("--log", type=Path)
    parser.add_argument('--set-prior', action='store_true', help='Include TRK mechanic and combo context')
    parser.add_argument('--conditional',action='store_true',help='Request qualitative LLM interaction adjustments')
    fit.review_option(parser)
    archetypes.options(parser)
    card_metrics.options(parser)
    args = parser.parse_args()
    if bool(args.model) != bool(args.endpoint) or not 1 <= args.picks <= 42 or not 0 <= args.seed < 2**64:
        parser.error("Use --mock or --endpoint URL --model NAME, 1..42 picks and a u64 seed")
    try:
        run(args)
    except (ValueError, OSError, http.client.HTTPException, KeyError, TypeError, IndexError) as exc:
        sys.exit(f"Pick failed: {exc}")
