"""Assembles and compiles the streamlined LangGraph state machine for Instagram image generation."""

from langgraph.graph import END, START, StateGraph

from app.graph.nodes import WorkflowNodes
from app.graph.routers import (
    after_planning_router,
    after_validate_images_router,
    after_validate_router,
    correction_router,
)
from app.graph.state import GenerationState


def build_generation_workflow(nodes: WorkflowNodes | None = None):
    """Build and compile the streamlined conditional LangGraph generation workflow."""
    wf_nodes = nodes or WorkflowNodes()
    graph = StateGraph(GenerationState)

    graph.add_node("validate_input", wf_nodes.validate_input_node)
    graph.add_node("plan_generation", wf_nodes.plan_generation_node)
    graph.add_node("generate_images", wf_nodes.generate_images_node)
    graph.add_node("validate_images", wf_nodes.finalize_dimensions_node)
    graph.add_node("review_quality", wf_nodes.review_quality_node)
    graph.add_node("correct_images", wf_nodes.correct_images_node)
    graph.add_node("finalize", wf_nodes.finalize_node)

    graph.add_edge(START, "validate_input")
    graph.add_conditional_edges(
        "validate_input",
        after_validate_router,
        {
            "plan_generation": "plan_generation",
            "finalize": "finalize",
        },
    )
    graph.add_conditional_edges(
        "plan_generation",
        after_planning_router,
        {
            "generate_images": "generate_images",
            "finalize": "finalize",
        },
    )
    graph.add_edge("generate_images", "validate_images")
    graph.add_conditional_edges(
        "validate_images",
        after_validate_images_router,
        {
            "review_quality": "review_quality",
            "finalize": "finalize",
        },
    )
    graph.add_conditional_edges(
        "review_quality",
        correction_router,
        {
            "correct_images": "correct_images",
            "finalize": "finalize",
        },
    )
    graph.add_edge("correct_images", "finalize")
    graph.add_edge("finalize", END)

    return graph.compile()
