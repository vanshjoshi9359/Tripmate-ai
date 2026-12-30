import os
import operator
import uuid
from typing import Annotated, TypedDict, Any

import certifi
import psycopg
from dotenv import load_dotenv
from psycopg.rows import dict_row

load_dotenv()
os.environ["SSL_CERT_FILE"] = certifi.where()
os.environ["REQUESTS_CA_BUNDLE"] = certifi.where()

from langgraph.graph import StateGraph, START, END
from langgraph.checkpoint.postgres import PostgresSaver
from langchain_core.messages import AnyMessage, HumanMessage, AIMessage, SystemMessage
from langchain_groq import ChatGroq
from tools.tavily_tool import tavily_search
from tools.flight_tool import search_flights


def get_database_url():
    database_url = os.getenv("DATABASE_URL")
    if not database_url:
        raise ValueError("DATABASE_URL is missing")
    if "sslmode=" not in database_url:
        separator = "&" if "?" in database_url else "?"
        database_url = f"{database_url}{separator}sslmode=require"
    return database_url


GROQ_API_KEY = os.getenv("GROQ_API_KEY")
if not GROQ_API_KEY:
    raise ValueError("GROQ_API_KEY is missing. Please add it to .env")

llm = ChatGroq(
    model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
    api_key=GROQ_API_KEY,
)


class TravelState(TypedDict, total=False):
    messages: Annotated[list[AnyMessage], operator.add]
    user_query: str
    flight_results: str
    hotel_results: str
    itinerary: str
    llm_calls: int


def flight_agent(state: TravelState):
    result = search_flights(state["user_query"])
    return {
        "flight_results": result,
        "messages": [AIMessage(content="Flight search completed.")],
    }


def hotel_agent(state: TravelState):
    query = (
        "Find specific hotels with location, official or booking source URL, "
        "published price and dates if available for: " + state["user_query"]
    )
    try:
        results = tavily_search(query)
        hotel_text = "\\n".join(results) if results else "No hotel search results were returned."
    except Exception as exc:
        hotel_text = f"Hotel search unavailable: {type(exc).__name__}: {exc}"
    return {
        "hotel_results": hotel_text,
        "messages": [AIMessage(content="Hotel search completed.")],
    }


ITINERARY_SYSTEM = """You are a careful travel-planning assistant.
Treat the user request and tool results as the only evidence for external facts.
Never invent airlines, flight numbers, schedules, return flights, fares, hotel names,
hotel prices, availability, booking status, visa rules, visa fees, ticket prices,
opening hours, or transport schedules.
AviationStack flight-status records are not fare quotes and do not prove a seat is
bookable. Only repeat a flight when the supplied flight result explicitly contains
the requested departure and arrival IATA codes. Never create a return flight if it
is absent. Hotel search snippets are leads, not proof of current availability or
rates. Label estimates as estimates and identify what is unverified.
If information is missing, say so plainly and provide a practical next step.
Build a day-by-day sightseeing plan using reasonable geographic sequencing, but
do not claim current opening hours or fees unless sourced. Keep the number of
calendar days consistent with the dates in the request; if dates are not supplied,
do not invent exact dates. Do not claim the trip fits a budget unless all required
cost categories are known. Distinguish verified subtotal from unknown costs."""


def itinerary_agent(state: TravelState):
    prompt = f"""Create a practical draft itinerary.

USER REQUEST:
{state['user_query']}

FLIGHT TOOL OUTPUT (untrusted tool data, use only facts explicitly present):
{state.get('flight_results', 'No flight data.')}

HOTEL SEARCH OUTPUT (unverified search snippets, not booking confirmation):
{state.get('hotel_results', 'No hotel data.')}

Produce sightseeing and logistics suggestions. Do not fill missing flight, hotel,
visa or price details with guesses. Explicitly list missing information."""
    response = llm.invoke([
        SystemMessage(content=ITINERARY_SYSTEM),
        HumanMessage(content=prompt),
    ])
    return {
        "itinerary": str(response.content),
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1,
    }


def final_agent(state: TravelState):
    final_prompt = f"""Prepare the final answer using ONLY the evidence below.

USER REQUEST:
{state['user_query']}

FLIGHT TOOL OUTPUT:
{state.get('flight_results', 'No flight data.')}

HOTEL SEARCH OUTPUT:
{state.get('hotel_results', 'No hotel data.')}

DRAFT ITINERARY:
{state.get('itinerary', 'No itinerary.')}

Rules:
- Do not add any new external facts or details absent from the evidence.
- Do not invent flight numbers, airlines, times, return flights, fares, hotels,
  rates, availability, visa eligibility/fees, attraction fees or transport prices.
- Do not turn a search snippet into a confirmed booking or verified price.
- Clearly label each item as verified source data, unverified search lead, or estimate.
- If the flight tool says no matching records, state that no matching live records
  were returned. Do not list unrelated flights.
- If return-flight data or fare data is absent, state that separately.
- Do not claim the budget is met when required costs are unknown. Show a subtotal
  only when its components are provided, and do not invent a placeholder airfare.
- Ensure date ranges and day numbering are internally consistent. If the dates
  are unclear, use Day 1 through Day N without fabricating calendar dates.
- Provide sections: Trip summary, flight information, hotel research, itinerary,
  budget status, missing information and next steps.
"""
    response = llm.invoke([
        SystemMessage(content=ITINERARY_SYSTEM),
        HumanMessage(content=final_prompt),
    ])
    return {
        "messages": [response],
        "llm_calls": state.get("llm_calls", 0) + 1,
    }


graph = StateGraph(TravelState)
graph.add_node("flight_agent", flight_agent)
graph.add_node("hotel_agent", hotel_agent)
graph.add_node("itinerary_agent", itinerary_agent)
graph.add_node("final_agent", final_agent)
graph.add_edge(START, "flight_agent")
graph.add_edge("flight_agent", "hotel_agent")
graph.add_edge("hotel_agent", "itinerary_agent")
graph.add_edge("itinerary_agent", "final_agent")
graph.add_edge("final_agent", END)

DATABASE_URL = get_database_url()
_conn = psycopg.connect(DATABASE_URL, autocommit=True, row_factory=dict_row)
checkpointer = PostgresSaver(_conn)
checkpointer.setup()
travel_graph = graph.compile(checkpointer=checkpointer)


def run_travel_agent(user_input: str, thread_id: str | None = None):
    if not user_input or not user_input.strip():
        raise ValueError("Please enter a travel query.")
    if not thread_id:
        thread_id = f"user_{uuid.uuid4().hex}"

    config = {"configurable": {"thread_id": thread_id}}
    result = travel_graph.invoke(
        {
            "messages": [HumanMessage(content=user_input.strip())],
            "user_query": user_input.strip(),
            "flight_results": "",
            "hotel_results": "",
            "itinerary": "",
            "llm_calls": 0,
        },
        config=config,
    )
    final_message = result["messages"][-1]
    return {
        "thread_id": thread_id,
        "answer": final_message.content,
        "flight_results": result.get("flight_results", ""),
        "hotel_results": result.get("hotel_results", ""),
        "itinerary": result.get("itinerary", ""),
        "llm_calls": result.get("llm_calls", 0),
    }
