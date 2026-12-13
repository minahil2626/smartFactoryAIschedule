"""Optimization job runner and multi-seed comparison coordinator."""
import json
import os
import statistics
import threading
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from app.algorithms.baseline import run_baseline
from app.algorithms.genetic_algorithm import run_genetic_algorithm
from app.algorithms.simulated_annealing import run_simulated_annealing
from app.database.db import SessionLocal
from app.models.sql_models import ActivityLogModel, OptimizationRunModel
from app.scheduling.evaluator import calculate_relative_gap
from app.scheduling.models import SchedulingProblem
from app.schemas.api_schemas import OptimizationRequest
from app.services.explanation_engine import generate_schedule_explanations


class JobTracker:
    """Thread-safe registry for active background optimization jobs."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: Dict[str, Dict[str, Any]] = {}

    def create(self, job_id: str, problem_name: str, algorithms: List[str], num_runs: int) -> None:
        with self._lock:
            self._jobs[job_id] = {
                "job_id": job_id,
                "status": "running",
                "problem_name": problem_name,
                "algorithms": algorithms,
                "num_runs": num_runs,
                "current_algorithm": algorithms[0] if algorithms else None,
                "current_run": 1,
                "progress_pct": 0.0,
                "current_best_makespan": None,
                "elapsed_sec": 0.0,
                "message": "Initializing optimization engine...",
                "cancel_requested": False,
                "run_id": None,
                "error": None,
                "started_at": datetime.now(timezone.utc).timestamp(),
            }

    def update(self, job_id: str, **kwargs: Any) -> None:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id].update(kwargs)
                self._jobs[job_id]["elapsed_sec"] = round(
                    datetime.now(timezone.utc).timestamp() - self._jobs[job_id]["started_at"], 2
                )

    def request_cancel(self, job_id: str) -> bool:
        with self._lock:
            if job_id in self._jobs:
                self._jobs[job_id]["cancel_requested"] = True
                return True
            return False

    def is_cancelled(self, job_id: str) -> bool:
        with self._lock:
            return bool(self._jobs.get(job_id, {}).get("cancel_requested", False))

    def get(self, job_id: str) -> Optional[Dict[str, Any]]:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            copy = dict(job)
            if copy["status"] == "running":
                copy["elapsed_sec"] = round(
                    datetime.now(timezone.utc).timestamp() - copy["started_at"], 2
                )
            return copy


job_tracker = JobTracker()


def _aggregate_comparison(
    all_trials: List[Dict[str, Any]], problem: SchedulingProblem
) -> List[Dict[str, Any]]:
    """Aggregate per-method statistics across 1..N seeds."""
    methods = list(dict.fromkeys(t["algorithm"] for t in all_trials))
    summary: List[Dict[str, Any]] = []
    for method in methods:
        rows = [t for t in all_trials if t["algorithm"] == method]
        makespans = [r["makespan"] for r in rows]
        times = [r["evaluation"]["computation_time_sec"] for r in rows]
        utils = [r["evaluation"]["machine_utilization_pct"] for r in rows]
        feasible_flags = [r["evaluation"]["feasible"] for r in rows]

        best_m = min(makespans)
        mean_m = statistics.mean(makespans)
        std_m = statistics.pstdev(makespans) if len(makespans) > 1 else 0.0
        worst_m = max(makespans)
        rel_gap = calculate_relative_gap(best_m, problem.reference_makespan)

        summary.append(
            {
                "method": method,
                "runs": len(rows),
                "best_makespan": round(best_m, 4),
                "mean_makespan": round(mean_m, 4),
                "std_makespan": round(std_m, 4),
                "worst_makespan": round(worst_m, 4),
                "relative_gap_pct": round(rel_gap, 4) if rel_gap is not None else None,
                "avg_utilization_pct": round(statistics.mean(utils), 2),
                "avg_time_sec": round(statistics.mean(times), 6),
                "all_feasible": all(feasible_flags),
                "seeds": [r.get("seed") for r in rows],
            }
        )
    return summary


def execute_optimization_sync(
    job_id: str,
    problem: SchedulingProblem,
    problem_ref_id: str,
    req: OptimizationRequest,
) -> str:
    """Execute optimization (single or multi-run), persist to SQLite, and return run_id."""
    run_id = job_id
    all_trials: List[Dict[str, Any]] = []
    best_by_algo: Dict[str, Dict[str, Any]] = {}

    # Compute comparable evaluation budget if both GA and SA run with fair_eval_budget=True
    ga_evals = req.ga_params.population_size + req.ga_params.generations * max(
        1, req.ga_params.population_size - req.ga_params.elitism_count
    )
    sa_evals = req.sa_params.iteration_limit
    shared_budget: Optional[int] = None
    if req.fair_eval_budget and "GA" in req.algorithms and "SA" in req.algorithms:
        shared_budget = max(ga_evals, sa_evals)

    total_tasks = sum(
        1 if algo == "Baseline" else req.num_runs for algo in req.algorithms
    )
    completed_tasks = 0

    try:
        for algo in req.algorithms:
            if job_tracker.is_cancelled(job_id):
                raise RuntimeError("Optimization cancelled by user.")

            if algo == "Baseline":
                job_tracker.update(
                    job_id,
                    current_algorithm="Baseline",
                    current_run=1,
                    message="Running Fixed Job-Order Baseline Heuristic...",
                )
                res = run_baseline(problem)
                res["seed"] = None
                all_trials.append(res)
                best_by_algo["Baseline"] = res
                completed_tasks += 1
                job_tracker.update(
                    job_id,
                    progress_pct=round(100.0 * completed_tasks / max(1, total_tasks), 1),
                    current_best_makespan=res["makespan"],
                )
                continue

            for r in range(req.num_runs):
                if job_tracker.is_cancelled(job_id):
                    raise RuntimeError("Optimization cancelled by user.")

                run_seed = req.seed + r
                base_pct = 100.0 * completed_tasks / max(1, total_tasks)
                slice_pct = 100.0 / max(1, total_tasks)

                def on_prog(done: int, total: int, cur_best: float, _algo=algo, _r=r) -> None:
                    frac = min(1.0, done / max(1, total))
                    job_tracker.update(
                        job_id,
                        current_algorithm=_algo,
                        current_run=_r + 1,
                        progress_pct=round(base_pct + frac * slice_pct, 1),
                        current_best_makespan=cur_best,
                        message=f"Running {_algo} (Run {_r + 1}/{req.num_runs}, Seed {run_seed}) — Best makespan: {cur_best:g}",
                    )

                if algo == "GA":
                    ga_max_evals = shared_budget if shared_budget else None
                    # Adjust generations ceiling if fair_eval_budget increased budget
                    ga_gens = req.ga_params.generations
                    if shared_budget:
                        step = max(1, req.ga_params.population_size - req.ga_params.elitism_count)
                        ga_gens = max(ga_gens, (shared_budget // step) + 5)
                    res = run_genetic_algorithm(
                        problem,
                        population_size=req.ga_params.population_size,
                        generations=ga_gens,
                        crossover_rate=req.ga_params.crossover_rate,
                        mutation_rate=req.ga_params.mutation_rate,
                        elitism_count=req.ga_params.elitism_count,
                        tournament_size=req.ga_params.tournament_size,
                        mutation_type=req.ga_params.mutation_type,
                        seed=run_seed,
                        max_evaluations=ga_max_evals,
                        progress_callback=on_prog,
                        stop_check=lambda: job_tracker.is_cancelled(job_id),
                    )
                elif algo == "SA":
                    sa_iters = shared_budget if shared_budget else req.sa_params.iteration_limit
                    res = run_simulated_annealing(
                        problem,
                        initial_temperature=req.sa_params.initial_temperature,
                        cooling_rate=req.sa_params.cooling_rate,
                        iteration_limit=sa_iters,
                        neighborhood=req.sa_params.neighborhood,
                        seed=run_seed,
                        auto_calibrate_temp=req.sa_params.auto_calibrate_temp,
                        progress_callback=on_prog,
                        stop_check=lambda: job_tracker.is_cancelled(job_id),
                    )
                else:
                    raise ValueError(f"Unsupported algorithm: {algo}")

                res["seed"] = run_seed
                all_trials.append(res)
                if algo not in best_by_algo or res["makespan"] < best_by_algo[algo]["makespan"]:
                    best_by_algo[algo] = res

                completed_tasks += 1
                job_tracker.update(
                    job_id,
                    progress_pct=round(100.0 * completed_tasks / max(1, total_tasks), 1),
                    current_best_makespan=best_by_algo[algo]["makespan"],
                )

        if job_tracker.is_cancelled(job_id):
            raise RuntimeError("Optimization cancelled by user.")

        comparison = _aggregate_comparison(all_trials, problem)
        explanations = generate_schedule_explanations(
            problem,
            best_by_algo,
            multi_run_stats=comparison if req.num_runs > 1 else None,
        )

        best_algo = explanations.get("winner")
        best_res = best_by_algo.get(best_algo) if best_algo else None
        best_makespan = best_res["makespan"] if best_res else None
        best_util = best_res["evaluation"]["machine_utilization_pct"] if best_res else None

        run_type = "multi_seed" if req.num_runs > 1 else ("compare" if len(req.algorithms) > 1 else "single")

        db = SessionLocal()
        try:
            record = OptimizationRunModel(
                id=run_id,
                run_type=run_type,
                problem_source=req.problem_source,
                problem_ref_id=problem_ref_id,
                problem_name=problem.name,
                n_jobs=problem.n_jobs,
                n_machines=problem.n_machines,
                n_ops=problem.n_ops,
                reference_makespan=problem.reference_makespan,
                reference_kind=problem.reference_kind,
                best_algorithm=best_algo,
                best_makespan=best_makespan,
                best_utilization=best_util,
                status="completed",
                config_json=json.dumps(req.model_dump()),
                results_json=json.dumps(best_by_algo),
                comparison_json=json.dumps(comparison),
                explanations_json=json.dumps(explanations),
                completed_at=datetime.now(timezone.utc),
            )
            db.add(record)
            db.add(
                ActivityLogModel(
                    action="Optimization Completed",
                    detail=f"{', '.join(req.algorithms)} on {problem.name} — Best: {best_algo} ({best_makespan:g})",
                    category="optimization",
                )
            )
            db.commit()
        finally:
            db.close()

        job_tracker.update(
            job_id,
            status="completed",
            progress_pct=100.0,
            run_id=run_id,
            current_best_makespan=best_makespan,
            message=f"Completed: {best_algo} achieved makespan {best_makespan:g}.",
        )
        return run_id

    except Exception as exc:
        db = SessionLocal()
        try:
            record = OptimizationRunModel(
                id=run_id,
                run_type="failed",
                problem_source=req.problem_source,
                problem_ref_id=problem_ref_id,
                problem_name=problem.name,
                n_jobs=problem.n_jobs,
                n_machines=problem.n_machines,
                n_ops=problem.n_ops,
                reference_makespan=problem.reference_makespan,
                reference_kind=problem.reference_kind,
                status="failed",
                error_message=str(exc),
                config_json=json.dumps(req.model_dump()),
                completed_at=datetime.now(timezone.utc),
            )
            db.add(record)
            db.add(
                ActivityLogModel(
                    action="Optimization Failed",
                    detail=f"{problem.name}: {exc}",
                    category="error",
                )
            )
            db.commit()
        finally:
            db.close()

        job_tracker.update(
            job_id,
            status="failed",
            error=str(exc),
            message=f"Optimization failed: {exc}",
        )
        return run_id


def start_optimization_background(
    problem: SchedulingProblem,
    problem_ref_id: str,
    req: OptimizationRequest,
) -> Dict[str, Any]:
    """Run inline on Vercel serverless or spawn a background thread locally."""
    job_id = uuid.uuid4().hex[:12]
    job_tracker.create(job_id, problem.name, req.algorithms, req.num_runs)

    if os.environ.get("VERCEL"):
        execute_optimization_sync(job_id, problem, problem_ref_id, req)
        status_obj = job_tracker.get(job_id) or {"status": "completed", "run_id": job_id}
        return {
            "job_id": job_id,
            "status": status_obj.get("status", "completed"),
            "run_id": status_obj.get("run_id", job_id),
            "error": status_obj.get("error"),
        }

    thread = threading.Thread(
        target=execute_optimization_sync,
        args=(job_id, problem, problem_ref_id, req),
        daemon=True,
    )
    thread.start()
    return {"job_id": job_id, "status": "running"}
