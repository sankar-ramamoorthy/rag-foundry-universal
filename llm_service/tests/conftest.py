import os

# The feasibility tests install a process-wide network guard (#516), so they
# run in their own process: FOUNDRY_FEASIBILITY=1 pytest tests/feasibility
if not os.getenv("FOUNDRY_FEASIBILITY"):
    collect_ignore = ["feasibility"]
