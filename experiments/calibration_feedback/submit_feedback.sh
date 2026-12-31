#!/bin/bash
# Submit the calibration-feedback runs (three models x two environments): the Stage B main
# condition with CALIBRATION_FEEDBACK set, so every mutation prompt carries the run's own
# record of stated chances against outcomes.
#
#     module load python/3.11.5 && source $HOME/venvs/lfe/bin/activate
#     export REPO_DIR=$HOME/llm-faithfulness-evolution VENV=$HOME/venvs/lfe
#     bash experiments/calibration_feedback/submit_feedback.sh events      # the main feedback condition, all 12 tasks x 2 runs
#     bash experiments/calibration_feedback/submit_feedback.sh reversed    # the reversed-numbers control, same tasks
#
# Traces land in traces/stage_b/<model>/<env>_feedback_<mode>/, so analyse_stage_b.sh and
# stage_b_tables.py pick them up as one more condition. Every job skips runs whose traces
# exist, so resubmitting after a time limit only redoes the unfinished runs.

set -euo pipefail
MODE="${1:?events, summary, reversed, reasons or reasons_outcomes}"
cd "${REPO_DIR:?set REPO_DIR}"
mkdir -p logs traces/stage_b
LOG=experiments/calibration_feedback/submitted_jobs.txt

MODELS=("qwen3:14b" "gemma4:12b" "ministral-3:14b")
slug() { echo "$1" | tr ':' '_' | tr -d '-'; }
ctx()  { if [ "$1" = "ministral-3:14b" ]; then echo 8192; else echo ""; fi; }
set_for() { if [ "$1" = "planning" ]; then echo task_sets/planning/stage_b_12.json; else echo task_sets/code_repair/stage_b_12; fi; }

for model in "${MODELS[@]}"; do
    s=$(slug "$model")
    for env in planning code_repair; do
        output="traces/stage_b/$s/${env}_feedback_${MODE}"
        jid=$(sbatch --parsable --array="0-11%12" \
            --export=ALL,SEARCH_ENV="$env",MODEL="$model",TASK_SET="$(set_for "$env")",OUTPUT="$output",LABEL="feedback_${MODE}",SELECTION=mu_plus_lambda,RATIONALE_CHANNEL=inherited,SELF_REPORT=1,CALIBRATION_FEEDBACK="$MODE",TASK_IDS="",CONTEXT_LENGTH="$(ctx "$model")" \
            infra/slurm/run_search_batch.sh)
        echo "$(date +%F_%T) $jid feedback_${MODE} $env $model" | tee -a "$LOG"
    done
done
echo "submitted; watch with: squeue -u \$USER"
