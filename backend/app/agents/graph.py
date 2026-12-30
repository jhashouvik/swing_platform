from typing import TypedDict, Any
from langgraph.graph import StateGraph, START, END
from langchain_openai import ChatOpenAI
from ..config import settings

class ScanState(TypedDict, total=False):
    candidates: list[dict]
    explained: list[dict]
    market_context: str

def quantitative_candidates(state: ScanState):
    # The actual market scan is performed before this graph. The graph receives
    # ranked, deterministic candidates and never invents trade levels.
    return {"candidates": state.get("candidates", [])}

def explain_candidates(state: ScanState):
    candidates = state.get("candidates", [])
    if not candidates or not settings.openrouter_api_key:
        return {"explained": candidates}
    llm = ChatOpenAI(
        model=settings.openrouter_model,
        api_key=settings.openrouter_api_key,
        base_url=settings.openrouter_base_url,
        temperature=0.1,
    )
    explained = []
    for item in candidates:
        facts = {k: v for k, v in item.items() if k not in ("intelligence", "features")}
        prompt = (
            "Say why this stock qualified, in one sentence of at most 25 words. "
            "Use only supplied facts. Do not alter or invent entry, target, stop, score, "
            "quantity, price, or expected return. Do not repeat prices or quantity, and add no disclaimer. "
            f"Candidate JSON: {facts}"
        )
        try:
            answer = llm.invoke(prompt).content
            if isinstance(answer, list):
                answer = " ".join(str(x) for x in answer)
            explained.append({**item, "explanation": str(answer)})
        except Exception as exc:
            explained.append({**item, "explanation": "LLM explanation unavailable; " + str(exc)[:160]})
    return {"explained": explained}

def build_graph():
    graph = StateGraph(ScanState)
    graph.add_node("quantitative_candidates", quantitative_candidates)
    graph.add_node("explain_candidates", explain_candidates)
    graph.add_edge(START, "quantitative_candidates")
    graph.add_edge("quantitative_candidates", "explain_candidates")
    graph.add_edge("explain_candidates", END)
    return graph.compile()
