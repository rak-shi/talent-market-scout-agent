
from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.memory import InMemorySaver

from app.graph.state import ScoutState
from app.graph import nodes


# ==================================================
# 1. CREATE GRAPH
# ==================================================

builder = StateGraph(ScoutState)


# ==================================================
# 2. REGISTER ALL NODES
# ==================================================

builder.add_node(
    "intake",
    nodes.intake_node
)

builder.add_node(
    "clarify",
    nodes.clarify_node
)

builder.add_node(
    "plan",
    nodes.plan_node
)

builder.add_node(
    "fetch",
    nodes.fetch_node
)

builder.add_node(
    "broaden",
    nodes.broaden_node
)

builder.add_node(
    "analyse",
    nodes.analyse_node
)

builder.add_node(
    "brief",
    nodes.brief_node
)


# ==================================================
# 3. STARTING POINT
# ==================================================

builder.add_edge(
    START,
    "intake"
)


# ==================================================
# 4. CLARIFICATION DECISION
# ==================================================

builder.add_conditional_edges(
    "intake",
    nodes.route_clarification,
    {
        "clarify": "clarify",
        "plan": "plan"
    }
)


# ==================================================
# 5. RESUME AFTER CLARIFICATION
# ==================================================

builder.add_conditional_edges(
    "clarify",
    nodes.route_after_clarification,
    {
        "plan": "plan",
        "stop": END
    }
)


# ==================================================
# 6. SEARCH PLANNING
# ==================================================

builder.add_edge(
    "plan",
    "fetch"
)


# ==================================================
# 7. POSTING AVAILABILITY DECISION
# ==================================================

builder.add_conditional_edges(
    "fetch",
    nodes.route_results,
    {
        "broaden": "broaden",
        "analyse": "analyse",
        "stop": END
    }
)


# ==================================================
# 8. SEARCH BROADENING LOOP
# ==================================================

builder.add_edge(
    "broaden",
    "fetch"
)


# ==================================================
# 9. MARKET ANALYSIS DECISION
# ==================================================

builder.add_conditional_edges(
    "analyse",
    nodes.route_after_analysis,
    {
        "brief": "brief",
        "stop": END
    }
)


# ==================================================
# 10. FINAL REPORT
# ==================================================

builder.add_edge(
    "brief",
    END
)


# ==================================================
# 11. CHECKPOINTING
# ==================================================

# Keeps interrupted graph state in memory.
checkpointer = InMemorySaver()


# ==================================================
# 12. COMPILE GRAPH
# ==================================================

graph = builder.compile(
    checkpointer=checkpointer
)
