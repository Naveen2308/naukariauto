export interface AccountSummary {
  id: number;
  email: string;
  display_name: string;
  naukri_username: string;
  profile_score: number;
  current_designation: string;
  has_token: number | boolean;
}

export interface AuthStatus {
  authenticated: boolean;
  user_id?: number | null;
  has_token?: boolean;
  expired: boolean;
  expires_at: number | null;
  username: string;
  display_name?: string;
  has_gemini_key: boolean;
  accounts?: AccountSummary[];
}

export interface EducationItem {
  degree?: string;
  course?: string;
  specialization?: string;
  institution?: string;
  year?: string | number;
  percentage?: string;
}

export interface EmploymentItem {
  company?: string;
  designation?: string;
  from?: string;
  to?: string;
  description?: string;
  is_current?: boolean;
}

export interface UserProfileData {
  name: string;
  email: string;
  phone: string;
  headline: string;
  summary: string;
  current_ctc: string;
  expected_ctc: string;
  notice_period: string;
  total_experience: string;
  current_designation: string;
  current_company: string;
  current_location: string;
  preferred_locations: string[];
  skills: string[];
  it_skills: string[];
  education: EducationItem[];
  employment: EmploymentItem[];
  dob: string;
  gender: string;
  profile_score: number;
}

export interface SchedulerSearchConfig {
  enabled: boolean;
  mode: "interval" | "daily" | string;
  interval_minutes: number;
  daily_time: string;
  max_applies_per_run: number;
  auto_apply: boolean;
  sensitive_question_mode: "queue" | "skip" | string;
  job_age_days: number;
}

export interface SchedulerProfileConfig {
  enabled: boolean;
  mode: "daily" | "interval" | string;
  interval_minutes: number;
  daily_time: string;
  headline_mode: "touch" | "ai_refresh" | string;
}

export interface SchedulerJobStatus<T> {
  enabled: boolean;
  running: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: string | null;
  last_summary: string;
  config: T;
}

export interface SchedulerStatus {
  job_search: SchedulerJobStatus<SchedulerSearchConfig>;
  profile_update: SchedulerJobStatus<SchedulerProfileConfig>;
}

export interface LiveJobPreview {
  job_id: string;
  title: string;
  company: string;
  location: string;
  salary?: string;
  experience?: string;
  tags?: string[];
  ai_score?: number;
  score_reason?: string;
  is_external_apply?: boolean;
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant" | "system";
  kind: "text" | "question" | "status" | "search_results";
  content: string;
  ts: string;
  meta?: {
    question_id?: number;
    job_id?: string;
    job_title?: string;
    company?: string;
    options?: string[];
    keyword?: string;
    location?: string;
    total?: number;
    jobs?: LiveJobPreview[];
  };
}

export interface WaitingQuestion {
  question_id: number;
  job_id: string;
  job_title: string;
  company: string;
  question_text: string;
  options: string[];
}

export interface ChatState {
  messages: ChatMessage[];
  busy: boolean;
  waiting_question: WaitingQuestion | null;
  pending_questions: PendingQuestion[];
}

export interface LiveEvent {
  ts?: string;
  kind: string;
  message: string;
  run_id?: string;
  job_id?: string;
  question_id?: number;
  status?: string;
  replay?: boolean;
  keyword?: string;
  location?: string;
  experience?: number;
  search_type?: string;
  count?: number;
  jobs?: LiveJobPreview[];
  chat_message?: ChatMessage;
  queries?: Array<{ keyword: string; location: string; experience: number; search_type?: string }>;
}

export interface AgentRun {
  id: string;
  run_type: string;
  status: string;
  summary: string;
  jobs_found: number;
  jobs_applied: number;
  jobs_skipped: number;
  jobs_failed: number;
  started_at: string;
  finished_at: string | null;
  logs: LiveEvent[];
}

export interface AgentRunDetail extends AgentRun {
  searches: SearchHistoryRecord[];
  applications: ApplicationRecord[];
  questions: PendingQuestion[];
}

export interface DiscoveredJob {
  job_id: string;
  title: string;
  company: string;
  location: string;
  salary: string;
  experience: string;
  jd_url: string;
  ai_score: number;
  score_reason: string;
  search_query: string;
  discovered_at: string;
  apply_status: string | null;
}

export interface ApplicationRecord {
  id: number;
  job_id: string;
  run_id?: string;
  title: string;
  company: string;
  location: string;
  salary: string;
  jd_url: string;
  ai_score: number;
  score_reason: string;
  status: string;
  error_message: string;
  applied_at: string;
}

export interface PendingQuestion {
  id: number;
  run_id: string;
  job_id: string;
  job_title: string;
  company: string;
  question_text: string;
  options: Array<{ label?: string; value?: string } | string>;
  status: string;
  answer: string;
  created_at: string;
  answered_at: string | null;
}

export interface ProfileUpdateRecord {
  id: number;
  source: string;
  mode: string;
  headline: string;
  status: string;
  error_message: string;
  updated_at: string;
}

export interface SearchHistoryRecord {
  id: number;
  query: string;
  location: string;
  results_count: number;
  searched_at: string;
}

export interface QaEntry {
  question: string;
  answer: string;
}

export interface AppSettings {
  search: {
    auto_detect_from_profile: boolean;
    keywords: string[];
    locations: string[];
    experience_min: number;
    experience_max: number;
    salary_min: number;
    pages_per_query: number;
    results_per_page: number;
  };
  apply: {
    score_threshold: number;
    daily_limit: number;
    delay_between_applies: number;
    delay_between_searches: number;
    skip_external_apply: boolean;
  };
  veto: {
    companies: string[];
    title_keywords: string[];
  };
  scheduler: {
    job_search: SchedulerSearchConfig;
    profile_update: SchedulerProfileConfig;
  };
  user_data: UserProfileData;
  expected_ctc_override: string;
  willing_to_relocate: boolean;
}

export interface DashboardData {
  auth: AuthStatus;
  stats: {
    applied_today: number;
    total_applied: number;
    total_failed: number;
    total_discovered: number;
    pending_questions: number;
    last_profile_update: {
      updated_at: string;
      status: string;
      mode: string;
    } | null;
  };
  limits: {
    daily_limit: number;
    score_threshold: number;
  };
  user_data: UserProfileData;
  scheduler: SchedulerStatus;
  recent_runs: AgentRun[];
  recent_applications: ApplicationRecord[];
  pending_questions: PendingQuestion[];
  profile_updates: ProfileUpdateRecord[];
}
