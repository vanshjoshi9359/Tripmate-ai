import uuid

from backend import run_travel_agent


if __name__ == "__main__":
    user_input = input("Enter your travel query: ").strip()
    response = run_travel_agent(
        user_input=user_input,
        # A fresh thread prevents old checkpointed messages from leaking
        # into a new test run.
        thread_id=f"test_{uuid.uuid4().hex}",
    )

    print("\\n========== FINAL RESPONSE ==========\\n")
    print(response["answer"])
    print("\\n========== FLIGHT TOOL DATA ==========\\n")
    print(response["flight_results"])
    print("\\n========== HOTEL SEARCH DATA ==========\\n")
    print(response["hotel_results"])
    print("\\n========== DRAFT ITINERARY ==========\\n")
    print(response["itinerary"])
    print(f"\\nLLM calls: {response['llm_calls']}")
