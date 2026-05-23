# TASK EXECUTION PROTOCOL

## Mandatory Execution Flow

1. Manager Agent creates task
2. Reviewer validates architecture
3. Security Agent validates risks
4. Worker Agent edits code
5. Reviewer validates diff
6. Manager updates memory

---

## Mandatory Rules

- Never skip reviewer validation
- Never bypass security review
- Never directly modify production contracts
- Never rewrite entire files unless approved
- Always perform surgical edits

---

## Before Every Edit

1. Read CURRENT_STATE.md
2. Read SYSTEM_INVARIANTS.md
3. Read FORBIDDEN_ACTIONS.md
4. Read related docs
5. Verify framework compatibility
6. THEN edit code