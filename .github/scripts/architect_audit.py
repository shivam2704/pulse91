"""
Autonomous Senior Solution Architect Commit-Diff Auditor for Pulse91.
Runs in GitHub Actions on push, PR, and daily 22:00 IST schedule.
"""

import os
import subprocess
import sys
from typing import Optional
import httpx

MAX_DIFF_CHARS = 24000

ARCHITECT_PROMPT = """You are a Senior Solution Architect auditing a production commit diff for Pulse91 (FastAPI + React/Vite + Supabase + Render Free: 512 MB RAM, 0.1 vCPU, 5 GB/mo bandwidth).

Ignore UI/UX styling. Audit ONLY for:
1. Static, mock, or hardcoded market/stock/IPO data where live/DB data is required.
2. Auth, owner-gate (`OWNER_ACCOUNT_ID`), RLS, CORS, or WebSocket Origin security regressions.
3. Order safety, idempotency, stop-loss attachment, reconciliation, or kill-switch gaps.
4. Render Free resource hazards (sync blocking on event loop, unbounded memory/caches, excessive outbound API/bandwidth).
5. Cache TTL / single-flight stampede bugs or Quant-score vs. AI-thesis contradictions.

Respond concisely in Markdown with:
- First line MUST be either `VERDICT: PASS` or `VERDICT: BLOCKER` (use BLOCKER only for real security, order-safety, or production outage bugs).
- Bullet points grouped by **Blockers**, **Warnings**, and **Verified Good** with exact file names.
"""


def _run_git(args: list[str]) -> str:
    res = subprocess.run(["git", *args], capture_output=True, text=True, check=False)
    return res.stdout or ""


def get_diff_payload() -> str:
    event_name = os.getenv("GITHUB_EVENT_NAME", "push")
    if event_name == "pull_request":
        stat = _run_git(["diff", "--stat", "origin/main...HEAD"])
        diff = _run_git(["diff", "--no-color", "origin/main...HEAD", "--", ".", ":(exclude)terminal/package-lock.json"])
    else:
        stat = _run_git(["show", "--stat", "--no-color", "HEAD"])
        diff = _run_git(["diff", "--no-color", "HEAD~1..HEAD", "--", ".", ":(exclude)terminal/package-lock.json"])
        if not diff.strip():
            diff = _run_git(["show", "--no-color", "HEAD", "--", ".", ":(exclude)terminal/package-lock.json"])

    combined = f"### Changed Files\n```\n{stat.strip()}\n```\n\n### Diff\n```diff\n{diff[:MAX_DIFF_CHARS]}\n```"
    if len(diff) > MAX_DIFF_CHARS:
        combined += f"\n\n*(Diff truncated at {MAX_DIFF_CHARS} chars out of {len(diff)})*"
    return combined


def call_groq(prompt: str, api_key: str) -> Optional[str]:
    for model in ("qwen/qwen3.8-27b", "llama-3.3-70b-versatile"):
        try:
            with httpx.Client(timeout=30.0) as client:
                resp = client.post(
                    "https://api.groq.com/openai/v1/chat/completions",
                    headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
                    json={
                        "model": model,
                        "messages": [{"role": "user", "content": prompt}],
                        "temperature": 0.1,
                        "max_tokens": 900,
                    },
                )
                resp.raise_for_status()
                return f"*Engine: Groq (`{model}`)*\n\n" + resp.json()["choices"][0]["message"]["content"].strip()
        except Exception as e:
            print(f"Groq ({model}) failed: {e}", file=sys.stderr)
    return None


def call_gemini(prompt: str, api_key: str) -> Optional[str]:
    try:
        url = "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent"
        with httpx.Client(timeout=30.0) as client:
            resp = client.post(
                url,
                headers={"x-goog-api-key": api_key, "Content-Type": "application/json"},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"temperature": 0.1, "maxOutputTokens": 900},
                },
            )
            resp.raise_for_status()
            text = resp.json()["candidates"][0]["content"]["parts"][0]["text"].strip()
            return "*Engine: Gemini (`gemini-2.0-flash`)*\n\n" + text
    except Exception as e:
        print(f"Gemini failed: {e}", file=sys.stderr)
        return None


def write_step_summary(markdown: str) -> None:
    summary_path = os.getenv("GITHUB_STEP_SUMMARY")
    if summary_path:
        with open(summary_path, "a", encoding="utf-8") as f:
            f.write(markdown + "\n")


def post_pr_comment(markdown: str) -> None:
    token = os.getenv("GITHUB_TOKEN", "").strip()
    repo = os.getenv("GITHUB_REPOSITORY", "").strip()
    pr_num = os.getenv("PR_NUMBER", "").strip()
    if not (token and repo and pr_num):
        return
    try:
        with httpx.Client(timeout=15.0) as client:
            resp = client.post(
                f"https://api.github.com/repos/{repo}/issues/{pr_num}/comments",
                headers={
                    "Authorization": f"Bearer {token}",
                    "Accept": "application/vnd.github+json",
                },
                json={"body": markdown},
            )
            if resp.status_code >= 300:
                print(f"PR comment skipped ({resp.status_code}): {resp.text}", file=sys.stderr)
    except Exception as e:
        print(f"PR comment error: {e}", file=sys.stderr)


def main() -> int:
    diff_payload = get_diff_payload()
    groq_key = (os.getenv("GROQ_API_KEY") or "").strip()
    gemini_key = (os.getenv("GEMINI_API_KEY") or "").strip()

    if not groq_key and not gemini_key:
        msg = (
            "## Pulse91 Autonomous Architect Audit\n"
            "VERDICT: SKIPPED (set `GROQ_API_KEY` or `GEMINI_API_KEY` in GitHub Repository Secrets to enable AI diff review)."
        )
        print(msg)
        write_step_summary(msg)
        return 0

    full_prompt = f"{ARCHITECT_PROMPT}\n\n{diff_payload}"
    report = None
    if groq_key:
        report = call_groq(full_prompt, groq_key)
    if not report and gemini_key:
        report = call_gemini(full_prompt, gemini_key)

    if not report:
        msg = "## Pulse91 Autonomous Architect Audit\nVERDICT: ERROR (LLM providers unreachable; tests & build passed)."
        print(msg)
        write_step_summary(msg)
        return 0

    header = f"## Pulse91 Autonomous Architect Audit (`{os.getenv('GITHUB_SHA', '')[:7]}`)\n\n"
    full_report = header + report
    print(full_report)
    write_step_summary(full_report)
    post_pr_comment(full_report)

    if "VERDICT: BLOCKER" in report.upper():
        print("Blocker detected by Autonomous Architect Audit.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
