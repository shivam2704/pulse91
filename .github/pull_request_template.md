## Summary
<!-- What changed and why? Keep this concise but specific enough for a reviewer to understand the motivation. -->

## Key Changes
<!-- Group changes by area/file (Backend Quant, Brokers/Trading Safety, Security/Auth, Frontend UI, Tests). -->
- **Area 1:** ...
- **Area 2:** ...

## Risk, Security & Trading Impact
<!-- Note any impact on live broker execution, Scoring v2 calibration, auth/multi-tenancy, or env vars. -->
- [ ] No unintended changes to live broker execution or Auto-Trader thresholds
- [ ] New/changed environment variables documented below (if any)
- [ ] Production auto-deploy (`deploy_oracle.yml` on `main`) considered

## Env Vars Required (if any)
<!-- e.g. OWNER_ACCOUNT_ID, GUEST_SIGNING_SECRET -->
- None

## Verification & Testing
<!-- Paste exact commands and results (pytest, npm run build, live NSE scan, screenshots). -->
- [ ] `pytest` passed
- [ ] `cd terminal && npm run build` passed
- [ ] Manual / live verification completed (details below)

```text
Paste test/diagnostic output here
```

## Notes / Follow-Ups
<!-- Known limitations, intentionally deferred items, or follow-up PRs. -->
- ...
