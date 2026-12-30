from tavily import TavilyClient
import os
from dotenv import load_dotenv

load_dotenv()

api_key = os.getenv("TAVILY_API_KEY")
client = TavilyClient(api_key=api_key) if api_key else None


def tavily_search(query: str) -> str:
    if client is None:
        return "Hotel search unavailable: TAVILY_API_KEY is not configured."

    response = client.search(query=query, max_results=5)
    results = []

    for i, item in enumerate(response.get("results", []), 1):
        title = item.get("title", "Unknown")
        url = item.get("url", "")
        snippet = (item.get("content") or "").strip()
        if len(snippet) > 300:
            snippet = snippet[:300].rsplit(" ", 1)[0] + "..."
        results.append(f"{i}. **{title}**\n   {url}\n   {snippet}")

    return "\n\n".join(results) if results else "No hotel search results were returned."
