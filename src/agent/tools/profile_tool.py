from typing import Optional

from langchain_core.tools import tool

from src.client.profile_client import ProfileClient

_profile_client: Optional[ProfileClient] = None


def init_profile_tool(profile_client: ProfileClient) -> None:
    global _profile_client
    _profile_client = profile_client


@tool
def get_user_profile() -> str:
    """Fetch the user's complete Naukri profile including name, skills, experience,
    education, employment history, CTC, and preferences. Use this to understand
    the user's background before generating search queries."""
    if not _profile_client:
        return "Error: Profile tool not initialized."

    profile = _profile_client.fetch_full_profile()
    if not profile:
        return "Failed to fetch profile from Naukri."

    result = f"""Name: {profile.name}
Current Role: {profile.current_designation} at {profile.current_company}
Location: {profile.current_location}
Experience: {profile.total_experience}
Current CTC: {profile.current_ctc}
Expected CTC: {profile.expected_ctc}
Notice Period: {profile.notice_period}
Headline: {profile.headline}
Skills: {', '.join(profile.skills)}
IT Skills: {', '.join(profile.it_skills)}
Preferred Locations: {', '.join(profile.preferred_locations) or 'Not specified'}
Profile Score: {profile.profile_score}/100
"""
    if profile.employment:
        result += "\nEmployment History:\n"
        for emp in profile.employment:
            current = " (Current)" if emp.get("is_current") else ""
            result += f"  - {emp.get('designation')} at {emp.get('company')}{current} ({emp.get('from')} to {emp.get('to', 'Present')})\n"

    if profile.education:
        result += "\nEducation:\n"
        for edu in profile.education:
            result += f"  - {edu.get('degree')} {edu.get('specialization')} from {edu.get('institution')} ({edu.get('year')})\n"

    return result


@tool
def update_naukri_profile(headline: str) -> str:
    """Update the user's Naukri profile headline to keep it active and visible to recruiters.

    Args:
        headline: The new profile headline text.
    """
    if not _profile_client:
        return "Error: Profile tool not initialized."

    if _profile_client.update_headline(headline):
        return f"Profile headline updated to: {headline}"
    return "Failed to update profile headline."


@tool
def upload_resume(file_path: str) -> str:
    """Upload a new resume to the user's Naukri profile.

    Args:
        file_path: Path to the resume file (PDF or DOC).
    """
    if not _profile_client:
        return "Error: Profile tool not initialized."

    if _profile_client.upload_resume(file_path):
        return f"Resume uploaded successfully from {file_path}."
    return "Failed to upload resume."
