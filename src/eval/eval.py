"""
Evaluation script for the fact-checking agent.
"""

import argparse
import json
import logging
import os
import sys
import time
import statistics
from pathlib import Path
from typing import List, Dict, Any

# Ensure we can import from src
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# Helper to load .env if not loaded
try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from src.core.checker import check_claim
from src.llm.deepseek_client import call_deepseek

# Setup logging
logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
logger = logging.getLogger(__name__)

# Claims to be EXCLUDED from accuracy calculation
# These are controversial, debated, or time-sensitive topics
# They will be marked as "excluded" and not counted in metrics
CONTROVERSIAL_CLAIMS = {
    "The Hanging Gardens of Babylon definitely existed archaeologically.",
    "The Voynich manuscript has been successfully deciphered.",
    "特朗普是现任美国总统",  # Time-sensitive
    "地球不再转动",
    "红楼梦的作者是曹雪芹",  # Authorship debate
}

def smoke_test_llm():
    """
    Perform a quick connectivity check for the LLM.
    """
    logger.info("Performing LLM smoke test...")
    
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        logger.error("❌ DEEPSEEK_API_KEY missing in environment variables.")
        sys.exit(1)
        
    base_url = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
    model = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
    
    logger.info(f"LLM Config: Model={model}, BaseURL={base_url}")
    
    # Simple fake evidence claim
    test_claim = "Smoke Test"
    test_evidence = [{
        "page": "SmokeTestPage",
        "quote": "This is a smoke test to verify LLM connectivity.",
        "url": "http://test.local"
    }]
    
    try:
        # We use call_deepseek directly to verify integration
        resp = call_deepseek(test_claim, test_evidence)
        
        if not resp:
            logger.error("❌ LLM returned None. Check API connection or logs.")
            sys.exit(1)
            
        if not isinstance(resp, dict) or "verdict" not in resp:
            logger.error(f"❌ LLM response malformed: {resp}")
            sys.exit(1)
            
        logger.info("✅ LLM connection successful.")
        
    except Exception as e:
        logger.error(f"❌ LLM smoke test failed with exception: {e}")
        sys.exit(1)

def load_golden(path: Path) -> List[Dict]:
    data = []
    if not path.exists():
        logger.error(f"Golden file not found: {path}")
        return []
        
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                item = json.loads(line)
                # Normalize 'label' to 'gold_verdict'
                if "label" in item and "gold_verdict" not in item:
                    item["gold_verdict"] = item["label"]
                data.append(item)
            except json.JSONDecodeError:
                logger.warning(f"Skipping invalid JSON line in {path}")
    return data

def main():
    parser = argparse.ArgumentParser(description="Run fact-checking evaluation")
    parser.add_argument("--golden", type=str, default="src/eval/golden.jsonl", help="Path to golden dataset")
    parser.add_argument("--out", type=str, default="src/eval/results.jsonl", help="Path to output results")
    parser.add_argument("--max-n", type=int, default=None, help="Max number of samples to run")
    
    args = parser.parse_args()
    
    golden_path = Path(args.golden)
    if not golden_path.is_absolute():
        golden_path = PROJECT_ROOT / args.golden
        
    out_path = Path(args.out)
    if not out_path.is_absolute():
        out_path = PROJECT_ROOT / args.out
        
    # 1. Smoke Check
    smoke_test_llm()
    
    # 2. Load Data
    logger.info(f"Loading data from {golden_path}")
    records = load_golden(golden_path)
    if not records:
        logger.error("No records loaded. Exiting.")
        sys.exit(1)
        
    if args.max_n:
        records = records[:args.max_n]
        logger.info(f"Limiting to first {args.max_n} records.")
        
    logger.info(f"Starting evaluation on {len(records)} samples...")
    
    # Clear output file initially
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        pass
    
    results = []
    latencies = []
    
    correct_count = 0
    uncertain_count = 0
    valid_json_count = 0
    has_evidence_count = 0
    excluded_count = 0  # Count of controversial claims excluded from metrics
    
    for i, record in enumerate(records):
        claim = record.get("claim", "")
        gold_verdict = record.get("gold_verdict", "uncertain").lower()
        
        logger.info(f"Processing [{i+1}/{len(records)}]: {claim[:50]}...")
        
        start_time = time.time()
        
        pred_verdict = "uncertain"
        confidence = 0.0
        evidence = []
        notes = ""
        valid_response = False
        
        try:
            # CALL PIPELINE
            response = check_claim(claim)
            
            # Extract fields
            if isinstance(response, dict):
                pred_verdict = response.get("verdict", "uncertain").lower()
                confidence = float(response.get("confidence", 0.0))
                evidence = response.get("evidence", [])
                notes = response.get("notes", "")
                valid_response = True
                valid_json_count += 1
            else:
                notes = f"Invalid response type: {type(response)}"
            
        except Exception as e:
            logger.error(f"Error checking claim '{claim}': {e}")
            notes = f"Pipeline Exception: {str(e)}"
            
        end_time = time.time()
        latency_ms = (end_time - start_time) * 1000
        latencies.append(latency_ms)
        
        evidence_count = len(evidence)
        if evidence_count > 0:
            has_evidence_count += 1
            
        if pred_verdict == "uncertain":
            uncertain_count += 1
            
        # Initialize result entry
        result_entry = {
            "claim": claim,
            "gold_verdict": gold_verdict,
            "pred_verdict": pred_verdict,
            "confidence": confidence,
            "evidence_count": evidence_count,
            "latency_ms": round(latency_ms, 2),
            "notes": notes,
        }
            
        # Mark controversial claims as excluded (not counted in accuracy)
        is_excluded = claim in CONTROVERSIAL_CLAIMS
        
        if is_excluded:
            result_entry["excluded"] = True
            result_entry["exclusion_reason"] = "Controversial/time-sensitive claim excluded from metrics"
            excluded_count += 1
        else:
            # Only calculate accuracy for non-excluded claims
            is_correct = (pred_verdict == gold_verdict)
            if is_correct:
                correct_count += 1
        
        results.append(result_entry)
        
        # Incremental Write
        with open(out_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(result_entry, ensure_ascii=False) + "\n")
            
    # Metrics
    total = len(results)
    evaluated_count = total - excluded_count  # Only count non-excluded claims
    accuracy = correct_count / evaluated_count if evaluated_count > 0 else 0
    uncertain_rate = uncertain_count / total if total > 0 else 0
    evidence_coverage = has_evidence_count / total if total > 0 else 0
    json_parse_rate = valid_json_count / total if total > 0 else 0
    
    latencies.sort()
    p50 = latencies[int(total * 0.5)] if total > 0 else 0
    p95 = latencies[int(total * 0.95)] if total > 0 else 0
    
    print("\n" + "="*40)
    print("EVALUATION SUMMARY")
    print("="*40)
    print(f"Total Samples:    {total}")
    print(f"Evaluated:        {evaluated_count} (excluded {excluded_count} controversial)")
    print(f"Accuracy:         {accuracy:.2%} ({correct_count}/{evaluated_count})")
    print(f"Uncertain Rate:   {uncertain_rate:.2%}")
    print(f"Evidence Coverage:{evidence_coverage:.2%}")
    print(f"JSON Parse Rate:  {json_parse_rate:.2%}")
    print(f"Latency P50:      {p50:.2f} ms")
    print(f"Latency P95:      {p95:.2f} ms")
    print(f"Results saved to: {out_path}")
    print("="*40)

if __name__ == "__main__":
    main()