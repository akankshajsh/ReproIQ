from langgraph.graph import StateGraph, START, END
from src.state.state import ReproIQState
from src.agents.investigation import investigation_node
from src.agents.experiment import experiment_node

graph = StateGraph(ReproIQState)

graph.add_node("investigation", investigation_node)
graph.add_node("experiment", experiment_node)

graph.add_edge(START, "investigation")
graph.add_edge("investigation", "experiment")
graph.add_edge("experiment", END)

app = graph.compile()