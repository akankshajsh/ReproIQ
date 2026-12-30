from langgraph.graph import StateGraph, START, END
from src.state.state import ReproIQState
from src.agents.investigation import investigation_node
from src.agents.experiment import experiment_node
from src.agents.model import MAX_ROUNDS


def after_investigation(state: ReproIQState) -> str:
    ready = state["investigation_result"].status == "READY_FOR_EXPERIMENT"
    return "experiment" if ready and state["repository"] == "ShopLab" else END


def after_experiment(state: ReproIQState) -> str:
    """Reinvestigate with the experiment results when nothing reproduced."""
    if state["failure_reproduced"] or state["iteration_count"] >= MAX_ROUNDS:
        return END
    return "investigation"


graph = StateGraph(ReproIQState)

graph.add_node("investigation", investigation_node)
graph.add_node("experiment", experiment_node)

graph.add_edge(START, "investigation")
graph.add_conditional_edges("investigation", after_investigation, ["experiment", END])
graph.add_conditional_edges("experiment", after_experiment, ["investigation", END])

app = graph.compile()
