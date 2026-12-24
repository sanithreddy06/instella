# Instella research index

- [Campus retrieval, grounding and security](P4_RESEARCH_REPORT.md) covers synthetic document retrieval, scripted grounding checks and SQLite scale. The experiment does not measure live Gemini or production latency.
- [Student risk evaluation](P5A_STUDENT_RISK_REPORT.md) covers rules and trained models on disjoint synthetic cohorts. The experimental model is a gated preview. Operational alerts use rules.
- [Career workflow evaluation](P5B_CAREER_WORKFLOW_REPORT.md) covers synthetic resume extraction, lexical and curated relationship ranking, and roadmap priorities. The relationship graph uses fixed rules and the rankings reuse labeled examples.
- [Machine-readable results](results/) contain measurements and fixed artifacts.

Application regression checks and dependency audits are recorded in [release verification](../documentation/RELEASE_VERIFICATION.md). They add no evidence about live-model accuracy or real student outcomes. Existing measured research artifacts were preserved.
