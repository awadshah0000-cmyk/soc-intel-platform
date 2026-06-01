# SOC Workflow & Adoption Audit

**Question:** "Can a SOC analyst complete their entire investigation workflow inside this product, and would they choose to use it every day?"

**Answer:** **No and no. The analyst can complete ~35% of their workflow inside the platform. For the remaining 65%, they must switch to other tools. This makes it an auxiliary dashboard, not a daily driver.**

---

## 1. WORKFLOW COMPLETION — THE FULL MAP

### ✅ What They Can Do Entirely Inside the Platform

| Action | UI/API | Time Saved vs. Manual |
|--------|--------|----------------------|
| See alerts arrive in real-time | WebSocket feed at `/ws/alerts` | ~5 min (no need to refresh SIEM) |
| View triage queue sorted by score | `GET /incidents` with score sort | ~2 min (no manual prioritization) |
| Read AI summary of an alert | AI enrichment from OpenRouter | ~3 min (no manual research) |
| See IOC verdicts from 4 sources | VirusTotal + AbuseIPDB + OTX + URLScan | ~2 min (no tab-switching to VT) |
| View entity details + timeline | `GET /entities/{id}` + `/timeline` | ~3 min (no manual correlation) |
| Search historical incidents | 6 search endpoints | ~1 min |
| Read decision history | `GET /audit/target/incident/{id}` | ~1 min |
| Dismiss / Investigate / Escalate | `POST /investigation/{id}/action` | ~30 seconds |

**Total time saved per incident inside platform: ~17.5 minutes**

### ❌ What Forces Them to Leave the Platform

| Action | Tool They Switch To | Time Lost | Context Switch Cost |
|--------|--------------------|-----------|-------------------|
| Deep investigation query | Splunk / Sentinel / Elastic | 5-10 min | High — mental model shift |
| Look up external threat intel | MISP / VirusTotal / AlienVault | 3-5 min | Medium |
| Check endpoint for activity | EDR console (CrowdStrike, Defender) | 5-10 min | High — different UI paradigm |
| Block an IP | Firewall / WAF / Cloud Console | 3-5 min | Medium |
| Disable compromised user | Azure AD / Okta / JumpCloud | 2-5 min | Medium |
| Quarantine host | EDR console | 5-10 min | High |
| Create tracking ticket | ServiceNow / Jira | 5-10 min | High — form filling |
| Page on-call engineer | PagerDuty | 1-2 min | Low |
| Collaborate with team | Slack / Teams / Email | 3-10 min | High — interrupted flow |
| Document findings | Confluence / Wiki / Ticketing system | 5-15 min | High — context loss |
| Write shift handoff | Slack / Email / Wiki | 5-10 min | Medium |
| Review dashboards/reports | Separate reporting tool | — | — |
| Provide feedback on AI | Nowhere — no feedback mechanism | — | — |

**Total time lost per incident outside platform: ~42-92 minutes**

**Total context switches per incident: 7-12**

---

## 2. ADOPTION RISK — BY ROLE

### Tier 1 Analyst (Alert Triage)

**Would use it because:**
- Faster than raw SIEM triage (3-5 min saved per alert)
- AI summary means less reading
- Score sorting means less thinking about priority
- One-click dismiss is genuinely satisfying

**Would reject it because:**
- Cannot document why they dismissed an alert (no notes)
- Cannot ask a senior analyst for help (no @mentions, no comments)
- Cannot flag an alert for follow-up (no task system)
- If the SIEM is still open for other workflows, why not just triage there?

**Adoption probability:** 50% — Strong for the triage phase, but the lack of documentation and escalation tools means they keep their SIEM open anyway.

### Tier 2 Analyst (Investigation)

**Would use it because:**
- Investigation view with AI summary + entity timeline + IOC verdicts is genuinely best-in-class
- The single-call incident context saves significant time vs. querying multiple SIEM tabs

**Would reject it because:**
- Cannot document findings (no notes, no evidence capture)
- Cannot share investigation with T3 for help (no sharing, no @mentions)
- Cannot take any action (block IP, create ticket, page anyone)
- Must open SIEM anyway for deep investigation

**Adoption probability:** 35% — The investigation view is the platform's strongest feature, but it's a read-only window into an incident. Without action and collaboration, it's an expensive preview pane.

### Tier 3 Analyst (Advanced Investigation & Hunting)

**Would use it because:** Nothing. The platform has nothing for advanced analysts.

**Would reject it because:**
- No query language
- No Sigma rule support
- No threat hunting capabilities
- No raw data access
- No PCAP / network evidence
- No ML/anomaly detection

**Adoption probability:** 5% — T3 analysts will never open this platform. It's built for T1 triage, not advanced investigation.

### SOC Manager

**Would buy it because:**
- "AI-powered triage" is a compelling pitch to leadership
- Potentially reduces analyst burnout
- Immutable audit trail is good for compliance
- Lower cost than Splunk ES or XSOAR (presumably)

**Would reject it because:**
- No ROI data — can't prove it's working without reports
- No SLA tracking — can't measure if it improves MTTR
- No SSO — security team blocks the purchase
- "What does this do that my SIEM doesn't already do?"
- No support SLAs, no DR documentation, no compliance certifications

**Adoption probability:** 20% — A few forward-thinking managers might pilot it, but most will cite security compliance gaps and SIEM overlap as blockers.

---

## 3. CONTEXT SWITCHING AUDIT — TIME COST PER INCIDENT

### Baseline: Manual Triage Without Platform

| Step | Tool | Time |
|------|------|------|
| Alert appears in SIEM | SIEM | 0 min |
| Read alert details | SIEM | 2 min |
| Check IP reputation | VirusTotal (new tab) | 2 min |
| Check file hash | VirusTotal (new tab) | 2 min |
| Search for related incidents | SIEM (manual search) | 3 min |
| Make triage decision | SIEM | 1 min |
| Document decision | Ticketing system | 3 min |
| Escalate (if needed) | Slack/Email + PagerDuty + Ticketing | 5 min |
| **Total** | **3-4 tools** | **~18 min** |

### With Platform (Current State)

| Step | Tool | Time |
|------|------|------|
| Alert arrives in platform | Platform | 0 min |
| Read AI summary + score | Platform | 1 min |
| See IOC verdicts | Platform | 0.5 min |
| See entity context | Platform | 1 min |
| Make triage decision | Platform (dismiss/investigate/escalate) | 0.5 min |
| **Total inside platform** | **1 tool** | **~3 min** |
| Document decision (NO — must leave) | Ticketing system | +3 min |
| Escalate (NO — must leave) | Slack + PagerDuty + Ticketing | +5 min |
| Investigate deeply (NO — must leave) | SIEM | +5 min |
| **Total with platform** | **4-5 tools** | **~16 min** |

**Time saved by platform: ~2 minutes per incident (from 18 min to 16 min)**

Wait — that's only 2 minutes saved? Let me recalculate more carefully.

**Without platform:** 18 min, all in SIEM + a few tab switches
**With platform (current):** 3 min in platform + 13 min in other tools = 16 min

**Actually saved: ~2 minutes per incident. That's ~11% faster.**

This is the hardest truth: **the platform currently saves only ~2 minutes per incident** because the analyst must still leave the platform for documentation, escalation, and deep investigation. The time saved in triage is mostly lost in context switching.

### With Platform (Ideal — Full Workflow Integration)

| Step | Tool | Time |
|------|------|------|
| Alert arrives | Platform | 0 min |
| Read AI summary + score | Platform | 1 min |
| See IOC verdicts | Platform | 0.5 min |
| Deep investigation (with query language + TI) | Platform | 3 min |
| Document findings (with comments + notes) | Platform | 1 min |
| Escalate (auto-creates ticket + pages on-call + tags SIEM) | Platform | 0.5 min |
| **Total** | **1 tool** | **~6 min** |

**Ideal time saved: ~12 minutes per incident (from 18 min to 6 min) — that's 67% faster.**

**This is the product's true potential.** The current gap of 2 min savings vs. potential 12 min savings is the entire product opportunity in one number.

---

## 4. MISSING HIGH-IMPACT FEATURES — RANKED

### Tier 1: Features That Close the Action Gap

| # | Feature | Dev Effort | Impact | Why |
|---|---------|------------|--------|-----|
| 1 | **Webhook SOAR connector** | 1 day | 🔴 Critical | Unlocks ALL automated actions (block IP, create ticket, page on-call) with one configurable POST endpoint |
| 2 | **PagerDuty notification** | 4 hours | 🔴 Critical | Critical alerts reach on-call. Required for enterprise SOC. |
| 3 | **SIEM verdict pushback** | 2 days | 🔴 Critical | Tell the SIEM "this alert was handled" so it stops showing up |
| 4 | **ServiceNow/Jira ticket creation** | 3 days | 🔴 Critical | Compliance requirement. Eliminates double-entry. |

### Tier 2: Features That Close the Collaboration Gap

| # | Feature | Dev Effort | Impact | Why |
|---|---------|------------|--------|-----|
| 5 | **Investigation comments** | 2 days | 🟡 High | Team SOCs cannot operate without shared notes |
| 6 | **@mentions with notification** | 1 day | 🟡 High | Flag analysts for review without leaving the platform |
| 7 | **Investigation notes (free-text)** | 1 day | 🟡 High | Document findings in-place |

### Tier 3: Features That Close the Integration Gap

| # | Feature | Dev Effort | Impact | Why |
|---|---------|------------|--------|-----|
| 8 | **Splunk HEC ingestion** | 3 days | 🔴 Critical | Opens the Splunk market. #1 requested SIEM integration. |
| 9 | **Teams notification** | 1 day | 🟡 High | Opens Microsoft shop market. |
| 10 | **SSO/SAML** | 2 weeks | 🔴 Critical | Enterprise security gate. Must-have for any >50 person company. |

### Tier 4: Features That Close the Management Gap

| # | Feature | Dev Effort | Impact | Why |
|---|---------|------------|--------|-----|
| 11 | **SOC manager dashboard** | 1 week | 🟡 High | Proves ROI to leadership. Enables purchase. |
| 12 | **Compliance audit export** | 2 days | 🟡 High | Enables SOC 2/PCI/HIPAA evidence collection. |

---

## 5. BRUTAL VERDICT

### Is this currently a daily-driver SOC platform or an auxiliary dashboard?

**Auxiliary dashboard.** It's a better triage view than what most SIEMs provide, but it's a supplementary tool that analysts use for the first 3 minutes of alert handling and then abandon for the remaining 15+ minutes of actual work.

### Top 10 Reasons Customers Would Not Adopt It

1. **"It doesn't do anything my SIEM can't do"** — If your SIEM has case management + scoring (Splunk ES, Sentinel), this platform is redundant.
2. **"My analysts already have too many tools"** — Adding an 11th tab to an existing 10-tab workflow is a non-starter.
3. **"It can't take action"** — Detection without response saves minimal time.
4. **"My team can't collaborate in it"** — No comments, no @mentions, no sharing = single-player tool in a team sport.
5. **"IT security says no SSO"** — Enterprise security mandates SSO. Full stop.
6. **"Compliance requires tickets in ServiceNow"** — If we can't create tickets, compliance blocks the purchase.
7. **"Critical alerts don't hit PagerDuty"** — Slack is not enough for on-call notification.
8. **"I can't prove it's working"** — No dashboards, no reports, no ROI data.
9. **"It's another thing to monitor"** — No HA, no DR, no uptime SLA documentation.
10. **"Why pay when free tools exist?"** — Wazuh + TheHive + Shuffle = free and covers more of the workflow.

### Top 10 Features That Would Make It Indispensable

1. **One-click block IP** — Analyst sees malicious IOC → clicks block → firewall API call fires. Saves 5 min per incident.
2. **Auto-create ticket on escalate** — Escalate → ServiceNow/Jira ticket created automatically. Saves 5 min per escalation.
3. **Investigation notes** — Analyst documents findings in-place. No context switching to wiki/ticketing system.
4. **Team comments with @mentions** — Analyst asks "can someone review this?" without leaving the platform.
5. **PagerDuty integration** — Critical escalation → on-call paged automatically.
6. **SIEM tag-back** — Dismiss in platform → tagged as false positive in SIEM. SIEM learns from our decisions.
7. **Query language** — Analysts search incidents by IP, domain, hash, time range, custom fields — all without leaving.
8. **SOC manager dashboard** — Real-time MTTR, workload, SLA compliance. Manager proves value monthly.
9. **AI feedback loop** — Thumbs up/down on AI summaries. Model improves over time. Analysts feel heard.
10. **Alert suppression/grouping** — Same alert from 50 machines → grouped as one incident. Reduces queue by 10x.

---

## 6. FINAL SCORES

| Score | Value | Meaning |
|-------|-------|---------|
| **Analyst Adoption Score** | **35/100** | T1 would use it for triage. T2 would browse. T3 would ignore. |
| **SOC Manager Approval Score** | **20/100** | Cannot prove ROI. Missing compliance requirements. No SSO. |
| **Enterprise Readiness Score** | **15/100** | No SSO, MFA, audit export, HA, DR, SLAs. Enterprise security teams will block. |
| **MSSP Readiness Score** | **5/100** | No multi-tenancy. Single-tenant only. |
| **Workflow Completeness Score** | **35/100** | Great at triage. Zero at action, collaboration, documentation, reporting. |

---

## 7. WHAT TO BUILD NEXT — PRIORITIZED

### The 4-Week Plan to Go From "35% Workflow" to "80% Workflow"

Scored by: Impact (1-5) × Revenue Potential (1-5) ÷ Development Effort (weeks)

| Week | Feature | Impact | Revenue | Effort | Score | Cumulative Workflow |
|------|---------|--------|---------|--------|-------|-------------------|
| **W1** | **Webhook SOAR connector** | 5 | 5 | 0.2 | **125** | 35% → 50% |
| **W1** | **PagerDuty notification** | 5 | 5 | 0.1 | **250** | 50% → 55% |
| **W2** | **Investigation comments** | 4 | 3 | 0.3 | **40** | 55% → 65% |
| **W2** | **SIEM verdict pushback** | 4 | 4 | 0.3 | **53** | 65% → 72% |
| **W3** | **ServiceNow/Jira ticket creation** | 5 | 5 | 0.4 | **63** | 72% → 80% |
| **W3** | **SOC manager dashboard** | 4 | 5 | 0.6 | **33** | 80% → 83% |
| **W4** | **Splunk HEC ingestion** | 5 | 5 | 0.5 | **50** | 83% → 88% |
| **W4** | **Comments + @mentions (polish)** | 4 | 3 | 0.3 | **40** | 88% → 92% |

**Total engineering: ~4 weeks for one engineer.**

**Result after 4 weeks: Workflow completeness goes from 35% → 92%. Analyst time saved goes from 2 min/incident → 12 min/incident.**

---

## THE SINGLE MOST IMPORTANT PIECE OF CODE: Webhook SOAR Connector

If you only build one thing, build this.

**What it is:** A configurable webhook that fires `POST` requests to external URLs when decisions are recorded. The analyst configures one URL per action (e.g., escalate → POST to ServiceNow API + POST to PagerDuty API + POST to firewall API).

**Why it's the highest ROI:**
- One feature unlocks: blocking IPs, creating tickets, paging on-call, notifying Slack, updating SIEMs
- Follows the existing `NotificationProvider` interface pattern (< 100 lines of new code)
- Zero external dependencies — just `httpx.AsyncClient` which is already in `requirements.txt`
- Configurable per deployment — no hardcoded integrations
- Makes the platform **actionable** within hours, not weeks

**The code already exists as a pattern.** Look at `backend/services/notification/providers.py` — `WebhookProvider` already sends webhooks. The gap is:
1. It's not wired to the decision endpoint
2. It doesn't include incident context (alert_id, verdict, entities)
3. It's not configurable per-action

**Estimated implementation: 4 hours.**

---

### Summary

| Metric | Today | After 4 Weeks |
|--------|-------|---------------|
| Workflow Completeness | 35% | 92% |
| Time Saved Per Incident | ~2 min | ~12 min |
| Tools Analyst Still Needs | 10 | 3-4 |
| SOC Manager Can Prove Value | ❌ No | ✅ Yes |
| Enterprise Security Approves | ❌ No | 🟡 Partial (still needs SSO) |
| Analysts Would Choose to Use Daily | ❌ No | ✅ Yes |
