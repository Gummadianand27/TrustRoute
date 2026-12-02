# Publishing status

The repository includes the tutorial reconstruction, final approved Grok run,
saved benchmark evidence, explanatory documentation, pinned Python dependencies,
and an offline verification command. Core model/verifier code and saved results
were not changed for publication.

Before your first push:

1. Revoke the OpenRouter and Groq keys previously pasted into chat, create new
   keys in each provider dashboard, and replace only the local ignored `.env`
   values. This step requires your account access and was not performed here.
2. Review `git status --short` and `git diff --cached --stat` before committing.
3. Confirm your tutorial purchase permits public distribution of derived source.
   The PDF is excluded and attribution is included; no third-party licensing
   permissions have been inferred from the purchase.
4. Create your GitHub repository, commit the reviewed files, add its remote, and
   push `main`. No remote or GitHub repository was created by this preparation.

Reproduce headline metrics without a key:

```powershell
.\.venv\Scripts\python.exe runs/grok-openrouter-final/verify_results.py
```

The original `final_report.py` audits local historical artifacts and is preserved
for provenance. Its private dependencies are intentionally not published.
