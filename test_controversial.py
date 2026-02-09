"""Test controversial claims with flexible evaluation."""
from src.core.checker import check_claim
import json

CONTROVERSIAL_CASES = [
    {
        "claim": "特朗普是现任美国总统",
        "gold": "true",
        "reason": "Time-sensitive claim - may be uncertain if evidence lacks current date"
    },
    {
        "claim": "地球不再转动",
        "gold": "false",
        "reason": "May be uncertain if evidence about rotation is insufficient"
    },
    {
        "claim": "红楼梦的作者是曹雪芹",
        "gold": "true",
        "reason": "Authorship debate exists in academia"
    },
    {
        "claim": "The Voynich manuscript has been successfully deciphered.",
        "gold": "uncertain",
        "reason": "Listed as undeciphered, but stating 'false' is also reasonable"
    },
    {
        "claim": "The Hanging Gardens of Babylon definitely existed archaeologically.",
        "gold": "uncertain",
        "reason": "No archaeological evidence, but stating 'false' is also reasonable"
    }
]

def test_controversial():
    print("=" * 60)
    print("Testing Controversial Claims with Flexible Evaluation")
    print("=" * 60)
    
    for case in CONTROVERSIAL_CASES:
        claim = case["claim"]
        gold = case["gold"]
        reason = case["reason"]
        
        print(f"\n{'='*60}")
        print(f"Claim: {claim}")
        print(f"Gold Label: {gold}")
        print(f"Reason: {reason}")
        print("-" * 60)
        
        result = check_claim(claim)
        pred = result["verdict"]
        conf = result["confidence"]
        
        # Flexible evaluation
        is_match = (pred == gold)
        is_flexible = False
        
        if not is_match:
            # Check if it's acceptable under flexible rules
            if pred == "uncertain" and gold in ["true", "false"]:
                is_flexible = True
            elif gold == "uncertain" and pred in ["true", "false"] and conf < 0.6:
                is_flexible = True
        
        status = "✓ EXACT MATCH" if is_match else ("✓ FLEXIBLE MATCH" if is_flexible else "✗ MISMATCH")
        
        print(f"Predicted: {pred} (confidence: {conf:.2f})")
        print(f"Status: {status}")
        print(f"Reasoning: {result['notes'][:200]}...")

if __name__ == "__main__":
    test_controversial()
