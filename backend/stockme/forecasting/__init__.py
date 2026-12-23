"""From a request to a locked forecast.

plan.py      what a run is asked to do
prompts.py   what each agent is told
answers.py   reading what comes back
budget.py    the spending limit
calls.py     one agent's request: its turn, its money, its retries, its record
pipeline.py  the order of the agents
combine.py   the maths that turns answers into a forecast
lock.py      writing the forecast
runner.py    runs in the background: start, stop, tidy up
"""
