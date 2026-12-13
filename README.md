# SmartFactory AI — Intelligent Scheduling. Optimized Production. 

Semester Project (AI-Based Factory Job Scheduling)
Team: Minahil sagheer kahloon
SAP: 70177791
SECTION: B

SmartFactory AI is a full-stack intelligent factory scheduling and optimization platform for the **Job Shop Scheduling Problem (JSSP)**. It implements and fairly compares **Genetic Algorithm (GA)**, **Simulated Annealing (SA)**, and a **Fixed Job-Order Baseline Heuristic** in Python, backed by a FastAPI + SQLite REST API and a React + TypeScript + Tailwind CSS + Plotly.js web application.

---

## Key Features

- **Custom Factory Setup & Job Management:** Add/rename/remove machines, build multi-operation jobs with strict precedence ordering, validate inputs, and import jobs from CSV.
- **Verified Benchmark Datasets:** Includes official Fisher-Thompson (`ft06`, `ft10`), Lawrence (`la01`, `la16`, `la21`, `la26`), and Taillard (`ta01`, `ta11`) benchmarks plus verification/synthetic instances and custom OR-Library `.txt`/CSV/JSON uploads. Proven optima are strictly distinguished from best-known upper bounds.
- **Shared Schedule Decoder & Evaluator:** Every candidate sequence is encoded as an operation-based permutation of job IDs and decoded by the exact same Python decoder (`app/scheduling/decoder.py`) and audited by the same independent 5-constraint feasibility validator (`app/scheduling/evaluator.py`).
- **Genuine Python AI Engines:**
  - **Genetic Algorithm (`app/algorithms/genetic_algorithm.py`):** Tournament selection, Precedence Preserving Order-based Crossover (POX), insertion/swap mutation, elitism, and fitness `1 / (1 + Makespan)`.
  - **Simulated Annealing (`app/algorithms/simulated_annealing.py`):** Swap/insert/mixed neighborhoods, optional neighbor-delta temperature calibration, geometric cooling, and Metropolis acceptance `P = exp(-delta / T)`.
  - **Baseline (`app/algorithms/baseline.py`):** Deterministic Fixed Job-Order Heuristic.
- **Interactive Visualization & Analytics:** Plotly.js Gantt charts (zoom, time-axis controls, machine/job filters, PNG download), convergence curves, temperature progression, multi-seed statistical comparisons, and mathematical metric breakdowns.
- **Smart AI Explanation ("Why This Schedule?"):** Deterministic, measurement-driven explanations of makespan improvements, bottleneck machines, utilization, and feasibility.
- **Downloadable Reports & SQLite Persistence:** Revisit past runs and export PDF (with embedded Gantt chart) and CSV experiment reports.

---

## Project Structure

```text
smartfactory-ai/
├── backend/
│   ├── app/
│   │   ├── main.py                     # FastAPI entrypoint
│   │   ├── api/routes.py               # REST API endpoints
│   │   ├── algorithms/
│   │   │   ├── baseline.py             # Fixed job-order heuristic
│   │   │   ├── genetic_algorithm.py    # Genetic Algorithm (GA)
│   │   │   └── simulated_annealing.py  # Simulated Annealing (SA)
│   │   ├── scheduling/
│   │   │   ├── models.py               # Problem & Schedule dataclasses
│   │   │   ├── decoder.py              # Shared schedule decoder
│   │   │   └── evaluator.py            # Shared evaluator & feasibility audit
│   │   ├── datasets/loader.py          # OR-Library / JSON / CSV parser & validator
│   │   ├── database/db.py              # SQLite SQLAlchemy setup
│   │   ├── models/sql_models.py        # SQLite ORM models
│   │   ├── schemas/api_schemas.py      # Pydantic v2 validation schemas
│   │   ├── services/
│   │   │   ├── factory_service.py      # Factory CRUD & seeding
│   │   │   ├── optimization_service.py # Background multi-seed runner
│   │   │   └── explanation_engine.py   # "Why This Schedule?" rule engine
│   │   └── reports/generator.py        # PDF (ReportLab) & CSV report export
│   ├── tests/
│   │   ├── test_scheduling_engine.py   # Core decoder, validator, GA, SA, metrics tests
│   │   └── test_api.py                 # End-to-end API, SQLite, & report tests
│   └── requirements.txt
├── frontend/
│   ├── src/
│   │   ├── charts/                     # Plotly Gantt, convergence, comparison charts
│   │   ├── components/                 # BrandLogo, MetricCard, WhyThisSchedule
│   │   ├── hooks/useActiveRun.tsx      # Shared active optimization state
│   │   ├── layouts/DashboardLayout.tsx # Deep Navy industrial sidebar shell
│   │   ├── pages/                      # Landing, Dashboard, Setup, Jobs, Benchmarks, etc.
│   │   ├── services/api.ts             # Typed REST API client
│   │   └── types/scheduling.ts         # TypeScript domain models
│   ├── package.json
│   └── vite.config.ts
├── data/
│   ├── benchmarks/                     # Verified FT, LA, Taillard instances & references CSV
│   └── sample_instances/               # Brute-force verified toy3x3 & synthetic instances
└── docs/
    └── project_documentation.md        # System architecture & evaluation guide
```

---

## Prerequisites

- **Python 3.10+** (verified on Python 3.14)
- **Node.js 18+ / 20+ LTS** and **npm**

---

## Installation & Execution

### 1. Start the Python FastAPI Backend

```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

The API will be available at `http://127.0.0.1:8000` (interactive OpenAPI docs at `http://127.0.0.1:8000/docs`).

### 2. Start the React Vite Frontend

Open a second terminal:

```powershell
cd frontend
npm install
npm run dev
```

Open `http://127.0.0.1:5173` in your browser. Vite proxies `/api/*` requests directly to `http://127.0.0.1:8000`.

### 3. Run Automated Tests

```powershell
cd backend
.\.venv\Scripts\python.exe -m pytest -v tests/
```

```powershell
cd frontend
npm run build
```
