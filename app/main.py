
import os
import json
import uuid

from pathlib import Path
from dotenv import load_dotenv
from langgraph.types import Command

from app.graph.workflow import graph


load_dotenv()


SAMPLES_DIR = Path("samples")
SAMPLES_DIR.mkdir(exist_ok=True)


def create_initial_state(
    role,
    location,
    experience,
    work_mode,
    currency
):

    return {
        "role": role,
        "location": location,
        "experience": experience,
        "work_mode": work_mode,
        "currency": currency,

        "salary_period": os.getenv(
            "ADZUNA_SALARY_PERIOD"
        ),

        "clarification_answers": {},
        "questions_asked": [],

        "search_titles": [],
        "date_range": "",
        "target_postings": 100,
        "search_attempt": 0,

        "postings": [],
        "total_postings": 0,

        "analysis": {},

        "final_brief": {},
        "markdown_report": "",

        "errors": [],
        "run_notes": []
    }


def save_report(result, request, run_type):

    brief = result.get("final_brief", {})
    markdown = result.get("markdown_report", "")

    if not brief:
        print("No final report was generated.")
        return

    # Save final JSON
    json_path = (
        SAMPLES_DIR / f"{run_type}_brief.json"
    )

    with open(json_path, "w", encoding="utf-8") as file:
        json.dump(brief, file, indent=4, ensure_ascii=False)

    # Save final Markdown
    markdown_path = (
        SAMPLES_DIR / f"{run_type}_brief.md"
    )

    markdown_path.write_text(
        markdown,
        encoding="utf-8"
    )

    # Save original input
    input_path = (
        SAMPLES_DIR / f"{run_type}_input.json"
    )

    with open(input_path, "w", encoding="utf-8") as file:
        json.dump(
            request,
            file,
            indent=4,
            ensure_ascii=False
        )

    # Save clarification questions and answers
    clarification = {
        "questions_asked": result.get(
            "questions_asked", []
        ),
        "answers_given": result.get(
            "clarification_answers", {}
        )
    }

    question_path = (
        SAMPLES_DIR / f"{run_type}_questions.json"
    )

    with open(question_path, "w", encoding="utf-8") as file:
        json.dump(
            clarification,
            file,
            indent=4,
            ensure_ascii=False
        )

    print("\nReports saved:")
    print(json_path)
    print(markdown_path)


def run_agent():

    print("\n================================")
    print("   TALENT MARKET SCOUT AGENT")
    print("================================\n")

    role = input("Enter job role: ").strip()

    location = input(
        "Enter hiring location: "
    ).strip()

    experience = input(
        "Experience (optional): "
    ).strip() or None

    work_mode = input(
        "Work mode (optional): "
    ).strip() or None

    currency = input(
        "Currency (INR/USD etc.): "
    ).strip().upper() or "INR"

    request = {
        "role": role,
        "location": location,
        "experience": experience,
        "work_mode": work_mode,
        "currency": currency
    }

    initial_state = create_initial_state(
        role,
        location,
        experience,
        work_mode,
        currency
    )

    # One unique thread for this hiring request
    config = {
        "configurable": {
            "thread_id": str(uuid.uuid4())
        }
    }

    print("\nStarting market research...\n")

    result = graph.invoke(
        initial_state,
        config=config
    )

    # Human-in-the-loop handling
    while result.get("__interrupt__"):

        interrupt_data = result["__interrupt__"][0].value

        print("\nCLARIFICATION REQUIRED")

        for question in interrupt_data["questions"]:
            print("\n" + question)

        print("\nPlease provide the details:")

        answers = {
            "role": input("Specific job role: ").strip(),
            "location": input("Specific location: ").strip()
        }

        result = graph.invoke(
            Command(resume=answers),
            config=config
        )

    # Check errors
    if result.get("errors"):
        print("\nExecution notes:")
        for error in result["errors"]:
            print("-", error)

    if not result.get("final_brief"):
        print("\nThe request could not be completed.")
        print("Please provide more specific role/location details.")
        return

    # Display report
    print("\n================================")
    print("       MARKET SUMMARY")
    print("================================")

    print(result["final_brief"]["summary"])

    print("\nHIRING OUTLOOK:")

    print(
        result["final_brief"]["hiring_outlook"]
    )

    # Display complete structured result
    print("\nFINAL MARKET BRIEF\n")

    print(json.dumps(
        result["final_brief"],
        indent=4,
        ensure_ascii=False
    ))

    run_type = (
        "ambiguous_request"
        if result.get("questions_asked")
        else "clear_request"
    )

    save_report(
        result,
        request,
        run_type
    )


if __name__ == "__main__":
    run_agent()
