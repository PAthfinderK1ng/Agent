"""DeepSeek (OpenAI-compatible) client wrapper."""

import json
import os

from dotenv import load_dotenv
from openai import OpenAI

from src.llm.prompts import SYSTEM_PROMPT, SEARCH_QUERY_PROMPT, build_user_prompt

# Load environment variables from .env file if present
load_dotenv()


def get_env(name: str) -> str | None:
    """Safely get environment variable."""
    return os.environ.get(name)


def call_deepseek(claim: str, evidence: list[dict]) -> dict | None:
    """
    Call DeepSeek API for fact-checking.
    Returns None if parsed failure or unconfigured environment.
    """
    api_key = get_env("DEEPSEEK_API_KEY")
    base_url = get_env("DEEPSEEK_BASE_URL")
    model = get_env("DEEPSEEK_MODEL") or "deepseek-chat"

    if not api_key:
        print("DeepSeek client error: DEEPSEEK_API_KEY not found in environment variables.")
        return None
    else:
        # Debug: confirm key loaded (masked)
        print(f"DeepSeek client loaded key: {api_key[:4]}***{api_key[-4:]}")

    # Ensure base_url is set, default to DeepSeek's if not provided but handle carefully
    # The user example sets base_url="https://api.deepseek.com"
    if not base_url:
        base_url = "https://api.deepseek.com"

    user_content = build_user_prompt(claim, evidence)

    try:
        client = OpenAI(api_key=api_key, base_url=base_url)
        
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": user_content},
            ],
            temperature=0,
            response_format={"type": "json_object"},
            stream=False
        )

        content = response.choices[0].message.content
        return json.loads(content)

    except Exception:
        return None


def generate_search_queries(claim: str) -> list[str]:
    """
    Generate search queries from a claim using LLM.
    """
    api_key = get_env("DEEPSEEK_API_KEY")
    base_url = get_env("DEEPSEEK_BASE_URL") or "https://api.deepseek.com"
    model = get_env("DEEPSEEK_MODEL") or "deepseek-chat"

    if not api_key:
        return [claim] # fallback

    prompt = SEARCH_QUERY_PROMPT.format(claim=claim)

    try:
        client = OpenAI(api_key=api_key, base_url=base_url)
        response = client.chat.completions.create(
            model=model,
            messages=[
                {"role": "user", "content": prompt},
            ],
            temperature=0,
            response_format={"type": "json_object"},
            stream=False
        )
        content = response.choices[0].message.content
        data = json.loads(content)
        queries = data.get("queries", [])
        # Fallback if empty
        if not queries:
            return [claim]
        return queries
    except Exception as e:
        print(f"Warning: generating search queries failed: {e}")
        return [claim]
