from src.core.checker import check_claim
import json

def verify():
    claim = "Minecraft is a sandbox video game developed by Mojang Studios."
    print(f"Checking claim: {claim}")
    result = check_claim(claim)
    
    print("-" * 50)
    print(f"Verdict: {result['verdict']}")
    print(f"Confidence: {result['confidence']}")
    print("-" * 50)
    print("Evidence used:")
    for e in result['evidence']:
        print(f"[{e.get('score', 'N/A')}] {e['quote'][:100]}...")
    print("-" * 50)
    print(f"Reasoning: {result['notes']}")

if __name__ == "__main__":
    verify()