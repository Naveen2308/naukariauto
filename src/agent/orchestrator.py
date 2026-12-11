from langchain_google_genai import ChatGoogleGenerativeAI
from langgraph.prebuilt import create_react_agent

from src.config.settings import AppConfig
from src.client.job_client import JobClient
from src.client.profile_client import ProfileClient
from src.db.tracker import JobTracker
from src.ai.questionnaire import QuestionnaireHandler
from src.agent.prompts.system_prompt import SYSTEM_PROMPT
from src.agent.tools.search_tool import search_naukri_jobs, init_search_tool
from src.agent.tools.apply_tool import apply_to_job, init_apply_tool
from src.agent.tools.history_tool import check_applied_history, init_history_tool
from src.agent.tools.user_input_tool import ask_user_approval, ask_user_sensitive
from src.agent.tools.profile_tool import get_user_profile, update_naukri_profile, upload_resume, init_profile_tool
from src.agent.callbacks import print_agent_step
from src.utils.logger import info, success, error


def _build_user_context(config: AppConfig) -> str:
    s = config.search
    v = config.veto
    u = config.user_data

    profile_section = f"""Name: {u.name or 'Not fetched'}
Current Role: {u.current_designation or 'N/A'} at {u.current_company or 'N/A'}
Current Location: {u.current_location or 'N/A'}
Headline: {u.headline or 'N/A'}
Summary: {u.summary[:300] if u.summary else 'N/A'}
"""

    employment_section = ""
    if u.employment:
        employment_section = "Employment History:\n"
        for emp in u.employment[:5]:
            current = " (Current)" if emp.get("is_current") else ""
            employment_section += f"  - {emp.get('designation', 'N/A')} at {emp.get('company', 'N/A')}{current}\n"

    education_section = ""
    if u.education:
        education_section = "Education:\n"
        for edu in u.education[:3]:
            education_section += f"  - {edu.get('degree', '')} {edu.get('specialization', '')} from {edu.get('institution', '')} ({edu.get('year', '')})\n"

    return f"""{profile_section}
Skills: {', '.join(u.skills)}
IT Skills: {', '.join(u.it_skills[:15])}
Experience: {u.total_experience}
Current CTC: {u.current_ctc}
Expected CTC: {config.expected_ctc_override or u.expected_ctc}
Notice Period: {u.notice_period}
Willing to Relocate: {config.willing_to_relocate}
{employment_section}
{education_section}
Search Keywords: {', '.join(s.keywords)}
Preferred Locations: {', '.join(s.locations)}
Experience Range: {s.experience_min}-{s.experience_max} years
Score Threshold: {config.apply.score_threshold}
Daily Apply Limit: {config.apply.daily_limit}
Veto Companies: {', '.join(v.companies) or 'None'}
Veto Title Keywords: {', '.join(v.title_keywords) or 'None'}
Profile Score on Naukri: {u.profile_score}
"""


def _ask_user_for_sensitive(question: str, options: list = None) -> str:
    from src.utils.logger import console
    console.print(f"\n[bold yellow]Sensitive question from employer:[/bold yellow]")
    console.print(f"  {question}")
    if options:
        console.print(f"  Options: {', '.join(str(o) for o in options)}")
    response = input("Your answer: ").strip()
    return response


def create_agent_executor(
    config: AppConfig,
    job_client: JobClient,
    profile_client: ProfileClient,
    tracker: JobTracker,
):
    questionnaire_handler = QuestionnaireHandler(config)

    init_search_tool(job_client, tracker, delay=config.apply.delay_between_searches)
    init_apply_tool(
        job_client, tracker, questionnaire_handler, config,
        delay=config.apply.delay_between_applies,
        ask_user_fn=_ask_user_for_sensitive,
    )
    init_history_tool(tracker)
    init_profile_tool(profile_client)

    tools = [
        get_user_profile,
        search_naukri_jobs,
        apply_to_job,
        check_applied_history,
        ask_user_approval,
        ask_user_sensitive,
        update_naukri_profile,
        upload_resume,
    ]

    from src.config.settings import get_gemini_api_key
    llm = ChatGoogleGenerativeAI(
        model="gemini-3.5-flash-lite",
        google_api_key=get_gemini_api_key(),
        temperature=0.1,
    )

    system_message = SYSTEM_PROMPT + "\n\nUser Profile & Preferences:\n" + _build_user_context(config)

    agent = create_react_agent(
        llm,
        tools,
        prompt=system_message,
    )

    return agent


def run_agent(config: AppConfig, job_client: JobClient, profile_client: ProfileClient, tracker: JobTracker) -> None:
    info("Starting Naukri Job Agent...")

    agent = create_agent_executor(config, job_client, profile_client, tracker)

    keywords = ", ".join(config.search.keywords) or ", ".join(config.user_data.skills[:3])
    locations = ", ".join(config.search.locations) or config.user_data.current_location
    user_input = (
        f"Search for jobs matching my profile. "
        f"Use these keywords: {keywords}. "
        f"Search in these locations: {locations}. "
        f"Also try skill combinations and job title variations from my profile. "
        f"Score all results, then show me the top matches (score >= {config.apply.score_threshold}) "
        f"and ask which ones I want to apply to."
    )

    try:
        result = agent.invoke(
            {"messages": [{"role": "user", "content": user_input}]},
            config={"recursion_limit": 100},
        )

        messages = result.get("messages", [])
        if messages:
            final_msg = messages[-1]
            content = final_msg.content if hasattr(final_msg, "content") else str(final_msg)
            if isinstance(content, list):
                content = "\n".join(
                    part.get("text", str(part)) if isinstance(part, dict) else str(part)
                    for part in content
                )
            print_agent_step("final", str(content))
        else:
            print_agent_step("final", "Agent finished.")

    except KeyboardInterrupt:
        info("\nAgent stopped by user.")
    except Exception as e:
        error(f"Agent error: {e}")
        raise
