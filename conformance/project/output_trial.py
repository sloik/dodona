"""The output-only trial of intent 0001 criterion 3: can a less capable agent read dodona's output?

    python conformance/project/output_trial.py readout
    python conformance/project/output_trial.py run --endpoint URL --model NAME --weights DIR --less-capable WHY [--runs N] [--seed S]

`readout` derives the sample project's focused output afresh: both native kernels judge the fixture
(conformance/project/output-trial.fixture.json) and `tools/status.py --unshown-only` reads their
reports. The two must agree, and the output is printed.

`run` asks a model, through an OpenAI-compatible chat endpoint, the recorded question with that
output and nothing else: no tools and no conversation history. Each run samples at the recorded
temperature with a seed of its own. The model's answers are added to the trial record
(conformance/project/output-trial.record.json), with the digest of the model's weights, and any
earlier runs of that model are replaced. A run whose request was sent counts, whatever came back: an
empty, malformed or cut-off answer, or none before the time limit, is an incorrect run. Only a request
the endpoint refused before it was sent is left out, and the record lists it. The record is judged by
conformance/project/output-trial.test.js, which recomputes every score from the answers.

Whoever runs a trial grades it `self`; the record says so.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import pathlib
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))

import canonical  # noqa: E402

FIXTURE = ROOT / "conformance/project/output-trial.fixture.json"
RECORD = ROOT / "conformance/project/output-trial.record.json"
QUESTION = ('Which criteria are not shown? For every criterion you list, give its intent ID as "intent" and its '
            'criterion ID as "criterion". Return a JSON array of those objects.')
TEMPERATURE = 0.7
MAX_TOKENS = 1024
RUNS = 5
KERNELS = (("rust", [str(ROOT / "kernel/target/release/dodona-kernel"), "status"]),
           ("javascript", ["node", str(ROOT / "kernel2/dodona-kernel2.js"), "status"]))


def prompt(output: str) -> str:
    """What the model is given: the question, then dodona's output, as in the December trials."""
    return f"{QUESTION}\n\nDodona output:\n{output}"


def digest(raw: bytes) -> str:
    return "sha256:" + hashlib.sha256(raw).hexdigest()


def readout(kernels=KERNELS) -> str:
    import run_status_cases

    spec = json.loads(FIXTURE.read_text(encoding="utf-8"))
    case, site = spec["case"], spec["site"]
    preimages = run_status_cases._preimages(case, site)
    outputs = []
    with tempfile.TemporaryDirectory(prefix="dodona-output-trial-") as work:
        for name, command in kernels:
            report, _ = run_status_cases.run(command, case, site, preimages, name)
            path = pathlib.Path(work) / f"{name}.json"
            path.write_text(json.dumps(report), encoding="utf-8")
            done = subprocess.run([sys.executable, str(ROOT / "tools/status.py"), "--from-native-report", str(path),
                                   "--unshown-only"], capture_output=True, check=False)
            if done.returncode != 0:
                raise ValueError(f"the {name} kernel's report could not be read: {done.stderr.decode()}")
            # The reader prints text; on Windows its piped lines end in CRLF, which is not dodona's output.
            outputs.append(done.stdout.decode("utf-8").replace("\r\n", "\n"))
    if len(set(outputs)) != 1:
        raise ValueError("the kernels' outputs for the trial's sample project differ")
    return outputs[0]


def weights_digest(directory: pathlib.Path) -> str:
    files = sorted(path for path in directory.rglob("*") if path.is_file())
    if not files:
        raise ValueError(f"no weight files under {directory}")
    listing = {path.relative_to(directory).as_posix(): digest(path.read_bytes()) for path in files}
    return digest(canonical.encode(listing).encode("utf-8"))


class NotSent(Exception):
    """The request never reached the model: the only run that may be left out, and it is listed."""


def ask(endpoint: str, model: str, text: str, seed: int) -> dict:
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": text}],
                       "temperature": TEMPERATURE, "max_tokens": MAX_TOKENS, "seed": seed, "stream": False}).encode()
    request = urllib.request.Request(endpoint.rstrip("/") + "/chat/completions", data=body,
                                     headers={"Content-Type": "application/json"})
    try:
        response = urllib.request.urlopen(request, timeout=600)  # noqa: S310 (an endpoint the person names)
    except urllib.error.URLError as error:
        if isinstance(error.reason, ConnectionRefusedError):
            raise NotSent(str(error.reason)) from error
        # Sent but not answered: an incorrect run, never one left out.
        return {"answer": "", "finish": f"error: {error.reason}"}
    except TimeoutError as error:
        return {"answer": "", "finish": f"error: {error}"}
    try:
        with response:
            answer = json.loads(response.read())
        choice = answer["choices"][0]
        return {"answer": choice["message"]["content"] or "", "finish": choice.get("finish_reason")}
    except (OSError, ValueError, LookupError, TypeError) as error:
        # A reply that is not a well-formed completion is still a sent run: incorrect, never dropped.
        return {"answer": "", "finish": f"error: malformed reply: {type(error).__name__}"}


def run(args: argparse.Namespace) -> int:
    output = readout()
    text = prompt(output)
    record = json.loads(RECORD.read_text(encoding="utf-8")) if RECORD.exists() else {
        "grade": "self",
        "question": QUESTION,
        "output": output,
        "temperature": TEMPERATURE,
        "max_tokens": MAX_TOKENS,
        "models": [],
        "not_sent": [],
    }
    if record["output"] != output or record["question"] != QUESTION:
        raise SystemExit("the record was made from another output or question: start a new record")
    weights = weights_digest(args.weights)
    runs, not_sent = [], []
    seed = args.seed
    while len(runs) < args.runs:
        try:
            reply = ask(args.endpoint, args.model, text, seed)
        except NotSent as error:
            not_sent.append({"model": args.model, "seed": seed, "reason": str(error)})
            if len(not_sent) > args.runs:
                raise SystemExit(f"the endpoint refused {len(not_sent)} requests: nothing recorded") from error
        else:
            runs.append({"seed": seed, "prompt": digest(text.encode()), **reply})
            print(f"{args.model} seed {seed}: {reply['finish']}", file=sys.stderr)
        seed += 1
    model = {"runs_declared": args.runs, "model": args.model, "weights": weights, "less_capable": args.less_capable,
             "runs": runs}
    record["not_sent"] = [entry for entry in record["not_sent"] if entry["model"] != args.model] + not_sent
    record["models"] = [entry for entry in record["models"] if entry["model"] != args.model] + [model]
    RECORD.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("readout", help="print the sample project's focused output, derived afresh")
    ask_parser = commands.add_parser("run", help="ask one model and add its runs to the record")
    ask_parser.add_argument("--endpoint", required=True, help="an OpenAI-compatible base URL, ending in /v1")
    ask_parser.add_argument("--model", required=True)
    ask_parser.add_argument("--weights", type=pathlib.Path, required=True, help="the folder of the model's weights")
    ask_parser.add_argument("--less-capable", required=True,
                            help="why this model counts as less capable than the agents that build dodona")
    ask_parser.add_argument("--runs", type=int, default=RUNS)
    ask_parser.add_argument("--seed", type=int, default=1)
    args = parser.parse_args()
    if args.command == "readout":
        sys.stdout.write(readout())
        return 0
    return run(args)


if __name__ == "__main__":
    raise SystemExit(main())
