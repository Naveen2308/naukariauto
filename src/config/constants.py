BASE_URL = "https://www.naukri.com"

ENDPOINTS = {
    "login": "/central-login-services/v1/login",
    "otp_send": "/central-login-services/v1/otp",
    "otp_verify": "/central-login-services/v0/otp-login",
    "job_search": "/jobapi/v3/search",
    "recommended_jobs": "/jobapi/v2/search/recom-jobs",
    "job_details": "/jobapi/v4/job/{job_id}",
    "apply": "/cloudgateway-workflow/workflow-services/apply-workflow/v1/apply",
    "chatbot_respond": "/cloudgateway-chatbot/chatbot-services/botapi/v5/respond",
    "apply_history": "/cloudgateway-apply/whtma-services/v0/applyapi/v5/history",
    "profile_dashboard": "/cloudgateway-mynaukri/resman-aggregator-services/v0/users/self/dashboard",
    "profile_update": "/cloudgateway-mynaukri/resman-aggregator-services/v1/users/self/fullprofiles",
    "profile_page": "/mnjuser/profile",
    "file_validation": "https://filevalidation.naukri.com/file",
    "resume_attach": "/cloudgateway-mynaukri/resman-aggregator-services/v0/users/self/profiles/{profile_id}/advResume",
    "full_profile": "/cloudgateway-mynaukri/resman-aggregator-services/v2/users/self",
    "profile_visibility": "/cloudgateway-mynaukri/resman-aggregator-services/v0/users/self/profiles/{profile_id}/profileVisibility",
    "skills_suggest": "/cloudgateway-mynaukri/resman-aggregator-services/v0/users/self/profiles/{profile_id}/skills",
    "education": "/cloudgateway-mynaukri/resman-aggregator-services/v0/users/self/profiles/{profile_id}/educations",
    "employment": "/cloudgateway-mynaukri/resman-aggregator-services/v0/users/self/profiles/{profile_id}/employments",
}

DEFAULT_HEADERS = {
    "accept": "application/json",
    "accept-language": "en-US,en;q=0.9",
    "clientid": "d3skt0p",
    "content-type": "application/json",
    "gid": "LOCATION,INDUSTRY,EDUCATION,FAREA_ROLE",
    "referer": "https://www.naukri.com/",
    "user-agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "x-requested-with": "XMLHttpRequest",
}

APPID_LOGIN = "103"
APPID_SEARCH = "109"
APPID_APPLY = "107"
APPID_PROFILE = "105"
APPID_HISTORY = "135"

SYSTEMID_LOGIN = "Naukri"
SYSTEMID_SEARCH = "jobseeker"
SYSTEMID_APPLY = "Naukri"
SYSTEMID_PROFILE = "Naukri"

NKPARAM_PUBLIC_KEY = (
    "-----BEGIN PUBLIC KEY-----\n"
    "MFwwDQYJKoZIhvcNAQEBBQADSwAwSAJBALrlQ+djR0RjJwBF1xuisHmdFv334MIm\n"
    "K6LgzJhmLhN7B5yuEyaKoasgXQk3+OQglsOaBxEJ0j5PcTL3nbOvt80CAwEAAQ==\n"
    "-----END PUBLIC KEY-----"
)

DEFAULT_SEARCH_PARAMS = {
    "noOfResults": 20,
    "urlType": "search_by_keyword",
    "searchType": "adv",
    "src": "jobsearchDesk",
    "latLong": "",
    "jobAge": 3,
}

# Naukri search filters are NOT hardcoded here on purpose.
# The first /jobapi/v3/search response contains a `clusters` object with the real,
# currently-valid filter IDs for that query. The AI planner picks filter IDs from
# those live clusters (see src/ai/planner.refine_queries_with_filters), and
# JobClient.search_jobs() forwards them as raw API query params.
