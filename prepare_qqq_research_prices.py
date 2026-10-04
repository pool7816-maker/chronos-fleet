"""Explicit CLI. No market request unless --apply and exact --expected-plan-sha256."""
import argparse
import json
from research_price_acquisition import acquire, plan


def main():
    parser=argparse.ArgumentParser(description="QQQ 별도 연구 가격 자료 준비")
    parser.add_argument("--start",required=True);parser.add_argument("--end",required=True)
    parser.add_argument("--reviewed-at",required=True)
    parser.add_argument("--apply",action="store_true")
    parser.add_argument("--expected-plan-sha256")
    args=parser.parse_args()
    result=acquire(plan(args.start,args.end,args.reviewed_at),apply=args.apply,
                   expected_plan_sha256=args.expected_plan_sha256)
    print(json.dumps(result,ensure_ascii=False))


if __name__=="__main__":main()
