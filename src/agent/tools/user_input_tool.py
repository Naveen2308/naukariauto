from langchain_core.tools import tool

from src.utils.logger import console


@tool
def ask_user_approval(message: str) -> str:
    """Present information to the user and ask for their approval or choice.
    Use this to show job lists and ask which ones to apply to.
    Use this for any decision that requires user input.

    Args:
        message: The message to show the user, including job details and the question.
    """
    console.print(f"\n[bold cyan]Agent asks:[/bold cyan]\n{message}\n")
    response = input("Your response: ").strip()
    return response or "No response from user."


@tool
def ask_user_sensitive(question: str, options: str = "") -> str:
    """Ask the user for sensitive information that the AI should not auto-fill.
    Use this for salary expectations, personal details, or any answer you're unsure about.

    Args:
        question: The screening question that needs the user's direct answer.
        options: Available options if it's a multiple choice question (comma-separated).
    """
    console.print(f"\n[bold yellow]Sensitive question from employer:[/bold yellow]")
    console.print(f"  {question}")
    if options:
        console.print(f"  Options: {options}")
    console.print("[dim]Please provide your answer directly.[/dim]")
    response = input("Your answer: ").strip()
    return response or "User did not provide an answer."
