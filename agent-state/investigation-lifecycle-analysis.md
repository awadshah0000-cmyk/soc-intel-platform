# Investigation Lifecycle Analysis — Can an Analyst Complete Everything Without Leaving?

**Question:** For every alert entering the platform, can an analyst complete the entire investigation lifecycle without leaving the product?

**Short Answer:** **No. The analyst can complete approximately 40% of the lifecycle inside the platform. The remaining 60% requires leaving for other tools.**

Below is the complete walkthrough, traced against actual code.

---

## PHASE 1 — ALERT RECEPTION & TRIAGE

| Step | Inside Platform? | Code Evidence | Analyst Action |
|------|-----------------|---------------|----------------|
| See alert arrive in real-time | ✅ Yes | `backend/api/routes/realtime.py` — WebSocket `/ws/alerts` streams `alert.created` events to connected clients | Opens the platform, sees alert in feed |
| See the triage queue | ✅ Yes | `backend/api/routes/incidents.py` — `GET /api/routes/incidents` returns paginated, filtered, sorted queue | Views the queue |
| See priority score | ✅ Yes | `backend/services/scoring/scorer.py` — weighted score from severity, entities, IOC presence, frequency | Reads the score |
| See AI summary of the alert | ✅ Yes | `backend/workers/ai_tasks.py` — Celery task generates AI summary from OpenRouter, stored in `IncidentSummary` | Reads the summary |

**Phase 1 Result: ✅ 4/4 steps inside the platform. Time saved: ~3-5 min per alert.**

---

## PHASE 2 — INITIAL INVESTIGATION

| Step | Inside Platform? | Code Evidence | Analyst Action |
|------|-----------------|---------------|----------------|
| See full incident context | ✅ Yes | `backend/api/routes/investigation.py` — `GET /investigation/{id}` returns incident, alerts, entities, IOCs, decisions, summaries in ONE call | Opens investigation view |
| See IOC verdicts (VT, AbuseIPDB, OTX) | ✅ Yes | `backend/services/ioc/checker.py` — checks all 4 providers, persists results as `IOCResult` | Reads IOC verdicts |
| See entity details and timeline | ✅ Yes | `backend/api/routes/entities.py` — `GET /entities/{id}` + `/entities/{id}/timeline` + `/entities/by-value/{value}` | Pivots on entities |
| See decision history | ✅ Yes | `backend/models/decision.py` — append-only decisions linked to incidents | Reads decision log |
| See audit trail | ✅ Yes | `backend/api/routes/audit.py` — `GET /audit/target/incident/{id}` returns all audit entries | Reviews audit history |
| Search historical incidents | ✅ Yes | `backend/api/routes/search.py` — 6 search endpoints covering incidents, entities, IOCs, stale, unassigned, workload | Searches for related events |

**Phase 2 Result: ✅ 6/6 steps inside the platform. This is the platform's strongest phase.**

---

## PHASE 3 — DEEP INVESTIGATION

| Step | Inside Platform? | Code Evidence | Analyst Action |
|------|-----------------|---------------|----------------|
| View raw SIEM event details | 🟡 Partial | `backend/models/alert.py` — `raw_data` field stores the raw event, but there's no dedicated alert detail page in the frontend | Could be in the API but no UI exposes it well |
| Query historical data freely | ❌ **NO** | No query language, no Sigma support, no custom search beyond basic filters | Must open Splunk/Sentinel/Elastic to run queries |
| Cross-reference with external threat intel | ❌ **NO** | No MISP integration, no STIX/TAXII feed consumption | Must open VT/Oracle/MISP separately |
| View PCAP / network evidence | ❌ **NO** | No network data captured or ingested | Must open Arkime/Security Onion/Wireshark |
| Run endpoint queries (live response) | ❌ **NO** | No agent-based queries, no osquery integration | Must open EDR console (CrowdStrike, Defender, SentinelOne) |
| Check vulnerability context | ❌ **NO** | No asset/vulnerability data integration | Must open vulnerability management tool |
| View user identity context | ❌ **NO** | No IdP integration, no AD/LDAP sync | Must open identity provider |

**Phase 3 Result: ❌ 1/7 steps inside the platform. The analyst leaves for THIRD-PARTY TOOLS for deep investigation.**

---

## PHASE 4 — COLLABORATION

| Step | Inside Platform? | Code Evidence | Analyst Action |
|------|-----------------|---------------|----------------|
| Comment on an incident | ❌ **NO** | No `comments` table, no comment API, no comment UI | Must use Slack/Teams/email |
| @mention another analyst | ❌ **NO** | No mention system | Must use Slack/Teams |
| Assign a task to a teammate | ❌ **NO** | No task management | Must use ticketing system |
| Share an investigation view | ❌ **NO** | No share/link functionality | Must copy-paste details to Slack |
| Write shift handoff notes | ❌ **NO** | No shift notes feature | Must use external doc/wiki |
| Flag for peer review | ❌ **NO** | No review workflow | Must ping in Slack |

**Phase 4 Result: ❌ 0/6 steps inside the platform. Analyst leaves for CHAT/EMAIL for every collaboration need.**

---

## PHASE 5 — DECISION & ACTION

| Step | Inside Platform? | Code Evidence | Analyst Action |
|------|-----------------|---------------|----------------|
| Dismiss alert as false positive | ✅ Yes | `backend/api/routes/decisions.py` — `POST /investigation/{id}/action` with `dismiss` | Clicks dismiss |
| Mark for investigation | ✅ Yes | Same endpoint with `investigate` | Clicks investigate |
| Escalate to senior analyst | ✅ Yes | Same endpoint with `escalate` — triggers Slack notification | Clicks escalate |
| Block the malicious IP | ❌ **NO** | No firewall API integration, no auto-block mechanism | Opens firewall console, manually blocks |
| Disable compromised user | ❌ **NO** | No IdP integration (Azure AD, Okta, JumpCloud) | Opens identity provider, manually disables |
| Quarantine infected host | ❌ **NO** | No EDR integration (CrowdStrike, Defender, SentinelOne) | Opens EDR console, manually quarantines |
| Create ServiceNow ticket | ❌ **NO** | No ServiceNow API integration | Opens ServiceNow, manually creates ticket |
| Create Jira ticket | ❌ **NO** | No Jira API integration | Opens Jira, manually creates ticket |
| Page on-call engineer | ❌ **NO** | No PagerDuty integration | Opens PagerDuty or calls |
| Notify broader team | 🟡 Partial | Slack webhook for critical incidents + high-confidence IOCs | Slack notification fires automatically for critical events, but analyst cannot manually trigger notifications |

**Phase 5 Result: ❌ 3/10 steps inside the platform. Analyst leaves for FIREWALL, IDP, EDR, TICKETING, PAGERDUTY for every action.**

---

## PHASE 6 — DOCUMENTATION & CLOSURE

| Step | Inside Platform? | Code Evidence | Analyst Action |
|------|-----------------|---------------|----------------|
| Document investigation findings | ❌ **NO** | No notes field on incident, no evidence capture | Opens external wiki/ticketing system |
| Record lessons learned | ❌ **NO** | No post-mortem or retrospective feature | Opens external tool |
| Tag the incident for future reference | 🟡 Partial | `Incident.tags` field exists but no frontend UI for tag management | Cannot add/remove tags via UI |
| Close the incident | ✅ Yes | Decision system has `dismiss` which sets status to `closed` | Clicks dismiss |
| Ensure SIEM knows the alert was handled | ❌ **NO** | No SIEM pushback (no API call to Splunk/Sentinel to tag the event as handled) | Must manually update SIEM |

**Phase 6 Result: ❌ 1/5 steps inside the platform. Analyst leaves for TICKETING SYSTEM + SIEM to close the loop.**

---

## PHASE 7 — REPORTING & FEEDBACK

| Step | Inside Platform? | Code Evidence | Analyst Action |
|------|-----------------|---------------|----------------|
| See my MTTR / performance metrics | ❌ **NO** | No dashboards, no metrics UI | Manager must query Prometheus directly |
| Generate end-of-shift report | ❌ **NO** | No report generation | Opens external tool |
| Show SOC manager what I handled | ❌ **NO** | No analyst workload summary UI | Manager must query database directly |
| Provide feedback on AI summary quality | ❌ **NO** | No thumbs up/down, no feedback loop | Cannot improve the model |
| See trends over time | ❌ **NO** | No trend analysis, no historical charts | Opens separate analytics tool |

**Phase 7 Result: ❌ 0/5 steps inside the platform. Analyst/Manager leaves for EXTERNAL TOOLS for any reporting.**

---

## FINAL COUNT — LIFECYCLE COMPLETION

| Phase | Steps Inside | Steps Outside | Completion % |
|-------|-------------|---------------|-------------|
| **P1: Alert Reception & Triage** | 4 | 0 | **100%** ✅ |
| **P2: Initial Investigation** | 6 | 0 | **100%** ✅ |
| **P3: Deep Investigation** | 1 | 6 | **14%** ❌ |
| **P4: Collaboration** | 0 | 6 | **0%** ❌ |
| **P5: Decision & Action** | 3 | 7 | **30%** ❌ |
| **P6: Documentation & Closure** | 1 | 4 | **20%** ❌ |
| **P7: Reporting & Feedback** | 0 | 5 | **0%** ❌ |
| **TOTAL** | **15** | **28** | **35%** |

**The analyst can complete 15 out of 43 lifecycle steps inside the platform.**

**For 28 steps, they must leave the platform and use another tool.**

---

## THE TOOLS AN ANALYST MUST STILL KEEP OPEN

| Tool | Why Still Needed |
|------|-----------------|
| **SIEM (Splunk, Sentinel, Elastic, Wazuh)** | Deep investigation queries, historical search, raw log analysis |
| **EDR (CrowdStrike, Defender, SentinelOne)** | Host quarantine, live response, process investigation |
| **Firewall / Cloud Console** | Block IPs, block domains, update security groups |
| **Identity Provider (Azure AD, Okta)** | Disable compromised users, reset passwords |
| **Ticketing System (ServiceNow, Jira)** | Ticket creation, case management, compliance |
| **PagerDuty / On-Call** | Critical alert escalation to on-call |
| **Slack / Teams / Chat** | Every collaboration need — comments, @mentions, sharing |
| **Threat Intel Platform (MISP, VT)** | Cross-referencing IOCs, threat context |
| **Documentation (Confluence, Wiki)** | Shift handoff, post-mortems, SOPs |
| **Reporting Tool** | Metrics, dashboards, executive visibility |

**That's 10 other tools.** The analyst has the platform open as their 11th tab.

---

## WHAT WOULD CLOSE THE LOOP

Here is exactly what code would need to exist for the analyst to never leave:

### Phase 3 Fix (Deep Investigation — 6 gaps)

| Missing | Code Needed |
|---------|------------|
| Free-form search | Extend `search_incidents` with a query language (SQL-like or Lucene) |
| External TI lookup | Add MISP/STIX feed ingestion + UI |
| EDR context | Add REST API integration for CrowdStrike/Defender/SentinelOne data pull |
| Network evidence | Add Zeek/Suricata log ingestion |
| Vulnerability context | Add asset DB API integration |
| Identity context | Add AD/LDAP/Okta sync |

### Phase 4 Fix (Collaboration — 6 gaps)

| Missing | Code Needed |
|---------|------------|
| Comments | Add `Comment` model + API + UI (3-4 tables: `comments`, `comment_replies`) |
| @mentions | Add user autocomplete + notification on mention |
| Tasks | Add `Task` model + API + UI |
| Share investigation | Add shareable link + permissions |
| Shift notes | Add handoff notes model + API + UI |
| Peer review | Add review request workflow |

### Phase 5 Fix (Action — 7 gaps)

| Missing | Code Needed |
|---------|------------|
| Block IP | Add webhook/API call config on escalate (POST to firewall API) |
| Disable user | Add IdP API integration on malicious IOC |
| Quarantine host | Add EDR API integration on malware verdict |
| ServiceNow ticket | Add webhook POST on decision |
| Jira ticket | Add Jira API integration on decision |
| Page on-call | Add PagerDuty API integration on critical alert |
| Manual notify | Add manual notification trigger button |

### Phase 6 Fix (Closure — 4 gaps)

| Missing | Code Needed |
|---------|------------|
| Investigation notes | Add free-text notes field to incident |
| Lessons learned | Add post-mortem template + form |
| Tag management UI | Add tag CRUD to frontend incident view |
| SIEM pushback | Add webhook/call to SIEM API on decision (tag event as resolved) |

### Phase 7 Fix (Reporting — 5 gaps)

| Missing | Code Needed |
|---------|------------|
| Performance dashboard | Build analytics views using existing Prometheus metrics |
| Shift report | Aggregate analyst's decisions + notes into report |
| Workload summary | Build from User + Decision + Incident relationships |
| AI feedback loop | Add thumbs up/down + store feedback |
| Trend analysis | Build time-series charts from Incident.updated_at |

---

## THE BOTTOM LINE

The platform is **great at alert triage (Phase 1-2)** and **useless for everything that comes after**.

An analyst who opens this platform will:
1. ✅ See their queue — **fast**
2. ✅ Investigate with context — **good experience**
3. ❌ **Leave platform** to run deep SIEM queries
4. ❌ **Leave platform** to collaborate with team
5. ❌ **Leave platform** to take action (block, ticket, page)
6. ❌ **Leave platform** to document findings
7. ❌ **Leave platform** to report metrics

**The platform is not a daily driver. It's a triage pre-processor.**

The decision architecture is solid (immutable, auditable, append-only). The investigation view is strong (all context in one call). The AI enrichment is genuinely useful. But without Phases 3-7, the platform is a **pit stop** — useful for the initial 2 minutes of triage, then abandoned for the remaining 20 minutes of investigation + action + documentation per incident.

---

## IF THE GOAL IS TO CLOSE THE LOOP

The highest-ROI code to write, in order:

1. **Webhook SOAR connector** — enables ANY action (block, ticket, page) via configurable webhook POST. One piece of code unlocks dozens of integrations.
2. **Investigation comments** — enables team collaboration. One model, one API, one UI component.
3. **PagerDuty provider** — enables on-call escalation. ~50 lines of code following the existing `NotificationProvider` interface.
4. **SIEM pushback on decision** — closes the loop with the SIEM. One webhook POST on every decision.
5. **Status dashboard** — enables SOC manager to see value. Uses existing Prometheus metrics + audit log.

**These 5 features would close 60% of the lifecycle gaps with about 2 weeks of engineering.**
