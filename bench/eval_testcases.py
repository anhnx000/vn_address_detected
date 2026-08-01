"""So khớp output với ``expected`` trong data/testcases.json.

    python -m bench.eval_testcases            # tóm tắt
    python -m bench.eval_testcases -v         # in chi tiết cả case đúng
    python -m bench.eval_testcases -f build/benchmark_messy.json

Thoát 0 khi mọi case đúng hoàn toàn — dùng được làm cổng CI.
"""

import argparse

from deploy.src import extractor as EA

import paths
from bench import scoring


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("-v", "--verbose", action="store_true",
                    help="in chi tiết cả case đã đúng")
    ap.add_argument("-f", "--file", default=paths.TESTCASES)
    args = ap.parse_args()

    cases = scoring.load_cases(args.file)
    tally = scoring.Tally()

    for tc in cases:
        got = EA.slim(EA.extract(tc["chunks_original"])["locations"])
        res = tally.add(scoring.compare(got, tc["expected"]))

        mark = "✅" if res.perfect else "❌"
        print(f"{mark} ex{tc['example_id']:>2}  {tc['note']}")
        if not res.perfect or args.verbose:
            scoring.print_diff_lines(res)

    print(f"\n{'=' * 64}")
    print(tally.summary())
    print(f"lệch trường         : {tally.bad_fields or 'không'}")
    return 0 if tally.n_perfect == tally.n_cases else 1


if __name__ == "__main__":
    raise SystemExit(main())
