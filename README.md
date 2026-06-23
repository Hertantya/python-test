# InterOpera Audit Report Engine

A command-line tool that extracts fund data from source documents, computes compliance figures, generates narratives, exports reports, and runs reconciliation checks — for Firm A and Firm B.

---

## Requirements

- Python 3.10 or later
- Dependencies listed in `requirements.txt`

---

## Setup (First Time Only)

**1. Create a virtual environment**

```bash
python -m venv venv
```

**2. Activate the virtual environment**

- Windows (PowerShell):
  ```powershell
  venv\Scripts\Activate.ps1
  ```
- Windows (Command Prompt):
  ```cmd
  venv\Scripts\activate.bat
  ```
- macOS / Linux:
  ```bash
  source venv/bin/activate
  ```

**3. Install dependencies**

```bash
pip install -r requirements.txt
```

---

## Workflow Overview

Run the commands below **in order** for a complete end-to-end run:

```
1. extract  →  2. review  →  3. run  →  4. reconcile
```

---

## Commands

### 1. `extract` — Build the draft knowledge graph

Reads the source documents in `sample_docs/` and builds a draft knowledge graph saved to `data/graph/draft_graph.json`.

```bash
python run.py extract
```

No arguments required.

---

### 2. `review` — Approve the draft graph

Opens an interactive review of the draft graph. You must approve it before proceeding to `run`.

```bash
python run.py review
```

**Options:**

| Flag | Description |
|------|-------------|
| `--yes` | Auto-approve without prompting (useful for CI/automation) |
| `--reviewer NAME` | Record the name of the reviewer in the audit log (default: `unspecified`) |

**Examples:**

```bash
# Interactive review (default)
python run.py review

# Auto-approve, recording the reviewer's name
python run.py review --yes --reviewer "John"
```

The approved graph is saved to `data/graph/approved_graph.json`.

---

### 3. `run` — Compute figures and export report

Reads the approved graph, computes all compliance figures, generates a written narrative, and exports an Excel report.

```bash
python run.py run --firm A
python run.py run --firm B
```

**Required argument:**

| Flag | Values | Description |
|------|--------|-------------|
| `--firm` | `A` or `B` | Which firm's configuration to use |

**Outputs:**

| File | Description |
|------|-------------|
| `data/output/report_a.xlsx` or `report_b.xlsx` | Excel compliance report |
| `data/output/narrative_a.txt` or `narrative_b.txt` | Written narrative summary |

> Note: You must run `extract` and `review` before this step. If no approved graph is found, the program will exit with an error message.

---

### 4. `reconcile` — Reconciliation and validation check

Compares computed figures against the answer key, checks traceability, and runs a firewall check on the narrative.

```bash
python run.py reconcile --firm A
python run.py reconcile --firm B
```

**Required argument:**

| Flag | Values | Description |
|------|--------|-------------|
| `--firm` | `A` or `B` | Which firm to reconcile |

**Outputs:**

| File | Description |
|------|-------------|
| `data/output/reconciliation_a.json` or `reconciliation_b.json` | Full reconciliation report in JSON format |

The command also prints a summary to the terminal showing PASS/FAIL counts and firewall check results.

---

### 5. `audit-log` — View the audit trail

Prints all recorded events from the append-only audit log to the terminal.

```bash
python run.py audit-log
```

No arguments required. The audit database is stored at `data/audit/audit_log.db`.

---

## Full Example Run (Firm A)

```bash
# Step 1: Extract data from source documents
python run.py extract

# Step 2: Review and approve the draft graph
python run.py review --yes --reviewer "Jane"

# Step 3: Compute figures and generate report for Firm A
python run.py run --firm A

# Step 4: Reconcile against answer key
python run.py reconcile --firm A

# (Optional) View the audit trail
python run.py audit-log
```

---

## Project Structure

```
python-test/
├── run.py                    # Main entry point — all commands run from here
├── requirements.txt          # Python dependencies
├── config/
│   ├── firm_a.yaml           # Configuration for Firm A
│   └── firm_b.yaml           # Configuration for Firm B
├── sample_docs/
│   ├── sample_fund_guidelines.pdf   # Source: fund guidelines
│   ├── sample_holdings.csv          # Source: portfolio holdings
│   ├── firm_A_answer_key.xlsx       # Expected figures for reconciliation (Firm A)
│   ├── firm_B_brief.md              # Firm B additional context
│   └── report_template.xlsx         # Excel template for output reports
├── data/                     # Generated files (created automatically)
│   ├── graph/                # Draft and approved knowledge graphs
│   ├── output/               # Reports, narratives, reconciliation results
│   └── audit/                # Audit log database
└── src/                      # Source code modules (do not modify)
```

---

## Notes

- Always run commands with the virtual environment **activated**.
- The `extract` → `review` → `run` order must be followed; skipping steps will produce an error.
- Firm A and Firm B use different configurations (grouping rules, output formats) defined in `config/`.
- All significant actions are recorded automatically in the audit log at `data/audit/audit_log.db`.
