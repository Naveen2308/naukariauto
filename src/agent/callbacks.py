from rich.panel import Panel

from src.utils.logger import console


def print_agent_step(step_type: str, content: str) -> None:
    styles = {
        "thought": ("dim cyan", "Thinking"),
        "action": ("bold green", "Action"),
        "observation": ("yellow", "Result"),
        "final": ("bold white", "Agent"),
    }
    style, label = styles.get(step_type, ("white", step_type))
    console.print(Panel(content, title=f"[{style}]{label}[/{style}]", border_style=style, expand=False))
