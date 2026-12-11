import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from fastapi import HTTPException
from starlette.responses import Response

from src.agent.autonomous_runner import AutonomousRunner
from src.agent.chat_manager import ChatSessionManager
from src.ai.json_utils import parse_llm_json
from src.ai.planner import generate_search_plan
from src.ai.questionnaire import QuestionnaireHandler, UNKNOWN_SENTINEL
from src.ai.scorer import evaluate_job_fit, is_experience_compatible, score_jobs
from src.client.job_client import Job
from src.config.settings import (
    AppConfig,
    SchedulerConfig,
    SchedulerProfileConfig,
    SchedulerSearchConfig,
)
from src.db.repository import DatabaseRepository
from src.scheduler.manager import SchedulerManager


def _fake_request(session_token: str = ""):
    cookies = {"naukri_app_session": session_token} if session_token else {}
    return SimpleNamespace(cookies=cookies, headers={})


class MultiUserDbAndSchedulerTests(unittest.TestCase):
    def test_multi_user_isolation_and_api_handlers(self) -> None:
        from src.api import server

        with tempfile.TemporaryDirectory() as tmp:
            test_repo = DatabaseRepository(db_path=Path(tmp) / "multi.db", migrate_legacy=False)
            test_sched = SchedulerManager(test_repo)
            test_chat = ChatSessionManager(test_repo)

            u1 = test_repo.get_or_create_user("alice@example.com", display_name="Alice")
            u2 = test_repo.get_or_create_user("bob@example.com", display_name="Bob")
            self.assertNotEqual(u1, u2)

            tok1 = test_repo.create_app_session(u1, nauk_at="at_alice")
            tok2 = test_repo.create_app_session(u2, nauk_at="at_bob")

            # Shared jobs table, isolated per-user matches, applications, and Q&A cache
            shared_job = Job(job_id="555001", title="Python Engineer", company="Acme", location="Hyderabad")
            test_repo.save_jobs([shared_job], search_query="Python", user_id=u1)
            test_repo.update_job_score("555001", 88.0, "Strong Python match", user_id=u1)
            test_repo.mark_applied("555001", status="applied", run_id="", user_id=u1)
            test_repo.upsert_qa_cache("willing to relocate?", "Yes", user_id=u1)

            with (
                patch.object(server, "repo", test_repo),
                patch.object(server, "scheduler", test_sched),
                patch.object(server, "chat_manager", test_chat),
            ):
                # Unauthenticated request must fail with 401
                with self.assertRaises(HTTPException) as ctx:
                    server.get_dashboard(_fake_request())
                self.assertEqual(ctx.exception.status_code, 401)

                # Alice sees her application and Q&A cache
                dash1 = server.get_dashboard(_fake_request(tok1))
                self.assertEqual(dash1["stats"]["total_applied"], 1)
                self.assertEqual(len(server.get_qa_cache(_fake_request(tok1))["entries"]), 1)

                # Bob sees zero applications and empty Q&A cache
                dash2 = server.get_dashboard(_fake_request(tok2))
                self.assertEqual(dash2["stats"]["total_applied"], 0)
                self.assertEqual(len(server.get_qa_cache(_fake_request(tok2))["entries"]), 0)

                # Bob updates his scheduler settings independently of Alice
                bob_cfg = test_repo.load_user_config(u2)
                req = server.SettingsUpdateRequest(
                    search=bob_cfg.search,
                    apply=bob_cfg.apply,
                    veto=bob_cfg.veto,
                    scheduler=SchedulerConfig(
                        job_search=SchedulerSearchConfig(enabled=True, interval_minutes=120),
                        profile_update=SchedulerProfileConfig(enabled=True, daily_time="08:30"),
                    ),
                    expected_ctc_override="12 LPA",
                    willing_to_relocate=False,
                )
                updated_bob = server.update_settings(req, _fake_request(tok2))
                self.assertTrue(updated_bob["scheduler"]["job_search"]["enabled"])
                self.assertFalse(test_sched.get_status(user_id=u1)["job_search"]["enabled"])
                self.assertEqual(len(test_repo.get_all_enabled_schedules()), 2)

                # Logout clears Bob's session cookie token
                resp = Response()
                server.auth_logout(_fake_request(tok2), resp)
                self.assertIsNone(test_repo.get_session_by_token(tok2))

            test_repo.close()

    def test_autonomous_runner_per_user_and_per_run_history(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = DatabaseRepository(db_path=Path(tmp) / "runner.db", migrate_legacy=False)
            uid = repo.get_or_create_user("dev@example.com", display_name="Dev")
            cfg = repo.load_user_config(uid)
            cfg.user_data.it_skills = ["Python", "FastAPI", ".NET Core"]
            cfg.search.keywords = ["Python developer"]
            cfg.search.locations = ["Hyderabad"]
            cfg.apply.score_threshold = 40
            cfg.apply.delay_between_applies = 0
            cfg.apply.delay_between_searches = 0
            repo.save_user_config(uid, cfg)

            job_ok = Job(
                job_id="1001",
                title="Python FastAPI Engineer",
                company="GoodCo",
                location="Hyderabad",
                tags=["Python", "FastAPI"],
            )
            job_vetoed = Job(
                job_id="1002",
                title="Software Engineer Intern",
                company="GoodCo",
                location="Hyderabad",
                tags=["Python"],
            )

            with patch("src.ai.scorer.get_gemini_api_key", return_value=""):
                scored = score_jobs([job_ok], cfg)
                self.assertGreaterEqual(scored[0].ai_score, 50)

            mock_auth = MagicMock()
            mock_auth.restore_session.return_value = True
            mock_auth.get_authenticated_session.return_value = (MagicMock(), {})
            mock_auth.token = "tok"

            mock_jc = MagicMock()
            mock_jc.search_jobs.return_value = ([job_ok, job_vetoed], {})
            mock_jc.fetch_job_description.return_value = "Build scalable Python FastAPI microservices and AI agents."
            mock_jc.apply_to_job.return_value = {"success": True}

            mock_pc = MagicMock()
            mock_pc.fetch_full_profile.return_value = None
            mock_pc.update_headline.return_value = True

            runner = AutonomousRunner(repo, user_id=uid)
            with (
                patch.object(runner, "_build_clients", return_value=(mock_auth, mock_jc, mock_pc, cfg, "")),
                patch("src.agent.autonomous_runner.generate_search_plan", return_value=[{"keyword": "Python", "location": "Hyderabad", "experience": 1}]),
                patch("src.ai.scorer.get_gemini_api_key", return_value=""),
            ):
                res = runner.run_search_and_apply(run_type="scheduled_search", auto_apply=True)

            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["jobs_applied"], 1)
            self.assertTrue(repo.has_applied("1001", user_id=uid))
            self.assertFalse(repo.has_applied("1002", user_id=uid))

            detail = repo.get_agent_run_detail(res["run_id"], user_id=uid)
            self.assertIsNotNone(detail)
            self.assertEqual(len(detail["searches"]), 1)
            self.assertEqual(len(detail["applications"]), 1)
            self.assertGreater(len(detail["logs"]), 0)

            cfg.user_data.headline = "Backend Engineer | Python & .NET Core"
            with patch.object(runner, "_build_clients", return_value=(mock_auth, mock_jc, mock_pc, cfg, "")):
                prof_res = runner.run_profile_refresh(source="scheduled", headline_mode="touch")
            self.assertEqual(prof_res["status"], "success")
            self.assertEqual(len(repo.get_profile_updates(user_id=uid)), 1)
            repo.close()

    def test_db_backed_questionnaire_and_chat_pause_resume(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = DatabaseRepository(db_path=Path(tmp) / "qa_chat.db", migrate_legacy=False)
            try:
                uid = repo.get_or_create_user("qa@example.com")
                cfg = repo.load_user_config(uid)
                cfg.user_data.notice_period = "15 Days or less"

                questions = [
                    {"questionId": "q1", "questionText": "What is your notice period?"},
                    {"questionId": "q2", "questionText": "Do you own a valid passport?"},
                ]
                asked = []

                def _ask(q_text: str, _opts: list) -> str:
                    asked.append(q_text)
                    return "Yes, valid until 2030"

                mock_ai = {
                    "1": {"answer": "15 Days or less", "confidence": "high"},
                    "2": {"answer": "NEEDS_USER", "confidence": "high"},
                }
                with patch("src.ai.questionnaire._ask_gemini_smart", return_value=mock_ai):
                    handler = QuestionnaireHandler(cfg, repo=repo, user_id=uid)
                    ans = handler.answer_questions(questions, ask_user_fn=_ask)

                self.assertEqual(ans["q1"], "15 Days or less")
                self.assertEqual(ans["q2"], "Yes, valid until 2030")
                self.assertEqual(asked, ["Do you own a valid passport?"])
                self.assertIn("do you own a valid passport?", repo.get_qa_cache(user_id=uid))

                # Second pass reads directly from user_qa_cache table without asking user
                asked.clear()
                ans2 = QuestionnaireHandler(cfg, repo=repo, user_id=uid).answer_questions(questions, ask_user_fn=_ask)
                self.assertEqual(ans2["q2"], "Yes, valid until 2030")
                self.assertEqual(asked, [])

                # Interactive chat pause & resume persisted per user
                chat = ChatSessionManager(repo)
                result_box = {}

                def _worker():
                    result_box["ans"] = chat._ask_user_in_chat(
                        job_id="999",
                        job_title="Backend Engineer",
                        company="Acme",
                        question_text="Do you have a driving license?",
                        options=["Yes", "No"],
                        user_id=uid,
                    )

                t = threading.Thread(target=_worker, daemon=True)
                t.start()
                for _ in range(30):
                    if chat.get_state(user_id=uid)["waiting_question"] is not None:
                        break
                    time.sleep(0.05)

                self.assertIsNotNone(chat.get_state(user_id=uid)["waiting_question"])
                chat.send_user_message("Yes", user_id=uid)
                t.join(timeout=3)
                self.assertEqual(result_box.get("ans"), "Yes")
                self.assertGreaterEqual(len(repo.get_chat_messages(user_id=uid)), 2)
            finally:
                repo.close()

    def test_parse_llm_json_with_control_chars_and_trailing_text(self) -> None:
        raw_list = '```json\n[\n  {"keyword": "Python\nDeveloper", "location": "Hyderabad", "experience": 1}\n]\n```\nNote: [extra]'
        parsed_list = parse_llm_json(raw_list, expect=list)
        self.assertEqual(len(parsed_list), 1)
        self.assertEqual(parsed_list[0]["location"], "Hyderabad")

        raw_dict = 'Here is the result:\n{"0": {"score": 85, "reason": "Good\tmatch\noverall"}}\nDone.'
        parsed_dict = parse_llm_json(raw_dict, expect=dict)
        self.assertEqual(parsed_dict["0"]["score"], 85)

    def test_diverse_search_plan_avoids_static_repeats(self) -> None:
        cfg = AppConfig()
        cfg.user_data.current_designation = "Software Engineer"
        cfg.user_data.it_skills = [".NET Core", "Python", "Langchain", "SQL Server"]
        cfg.user_data.preferred_locations = ["Hyderabad", "Bangalore", "Remote", "Pune"]
        recent = [{"query": "Software Engineer", "location": "Hyderabad"}]

        with patch("src.ai.planner.get_gemini_api_key", return_value=""):
            plan = generate_search_plan(cfg, max_queries=None, recent_searches=recent)

        self.assertGreater(len(plan), 6)
        types = {q["search_type"] for q in plan}
        locs = {q["location"] for q in plan}
        self.assertGreaterEqual(len(types), 2)
        self.assertGreaterEqual(len(locs), 3)
        self.assertNotIn(("software engineer", "hyderabad"), {(q["keyword"].lower(), q["location"].lower()) for q in plan})

    def test_refine_queries_uses_only_live_cluster_ids(self) -> None:
        from src.ai import planner

        cfg = AppConfig()
        cfg.user_data.current_designation = "Backend Engineer"
        cfg.user_data.it_skills = ["Python", "FastAPI"]
        cfg.user_data.expected_ctc = "12 LPA"

        queries = [
            {
                "keyword": "Python",
                "location": "Remote",
                "experience": 2,
                "search_type": "remote_focus",
            }
        ]
        clusters = {
            "salaryRange": [{"id": "6to10", "label": "6-10 Lacs", "count": 120}],
            "wfhType": [{"id": "2", "label": "Remote", "count": 40}],
        }
        llm_reply = json.dumps([
            {
                "keyword": "Python",
                "location": "Remote",
                "experience": 2,
                "search_type": "remote_focus",
                "filters": {
                    "salaryRange": "6to10",
                    "wfhType": ["2", "999"],       # 999 is not a real id -> dropped
                    "industryTypeGid": "777",       # group not in clusters -> dropped
                },
            }
        ])
        fake_llm = MagicMock()
        fake_llm.invoke.return_value = MagicMock(content=llm_reply)

        with (
            patch("src.ai.planner.get_gemini_api_key", return_value="fake-key"),
            patch("langchain_google_genai.ChatGoogleGenerativeAI", return_value=fake_llm),
        ):
            refined = planner.refine_queries_with_filters(queries, clusters, cfg)

        self.assertEqual(len(refined), 1)
        self.assertEqual(refined[0]["keyword"], "Python")
        self.assertEqual(refined[0]["filters"], {"salaryRange": "6to10", "wfhType": "2"})

        # No API key -> queries come back broad/unfiltered
        with patch("src.ai.planner.get_gemini_api_key", return_value=""):
            unchanged = planner.refine_queries_with_filters(queries, clusters, cfg)
        self.assertEqual(unchanged, queries)

    def test_fetch_job_description_cleans_html(self) -> None:
        from src.client.job_client import JobClient

        sess = MagicMock()
        sess.get.return_value = MagicMock(
            status_code=200,
            json=lambda: {"jobDetail": {"description": "<p>Build <b>ASP.NET Core</b> &amp; Python APIs.</p>"}},
        )
        jc = JobClient(sess, "tok")
        self.assertEqual(jc.fetch_job_description("999"), "Build ASP.NET Core & Python APIs.")

        # ReCAPTCHA (406) stops further detail requests immediately
        sess.get.return_value = MagicMock(status_code=406, json=lambda: {"message": "recaptcha required"})
        self.assertEqual(jc.fetch_job_description("1000"), "")
        self.assertTrue(jc.details_blocked_by_recaptcha)
        call_count_before = sess.get.call_count
        self.assertEqual(jc.fetch_job_description("1001"), "")
        self.assertEqual(sess.get.call_count, call_count_before)

    def test_experience_filter_and_human_fit_review_pipeline(self) -> None:
        cfg = AppConfig()
        cfg.user_data.total_experience = "1.0"
        cfg.user_data.it_skills = ["Python", ".NET Core", "SQL Server"]
        cfg.apply.score_threshold = 50
        cfg.apply.daily_limit = 5
        cfg.apply.delay_between_applies = 0
        cfg.apply.delay_between_searches = 0

        self.assertFalse(is_experience_compatible("5-8 Yrs", cfg)[0])
        self.assertTrue(is_experience_compatible("0-2 Yrs", cfg)[0])
        self.assertTrue(is_experience_compatible("1-3 Yrs", cfg)[0])
        self.assertTrue(is_experience_compatible("", cfg)[0])

        with tempfile.TemporaryDirectory() as tmp:
            repo = DatabaseRepository(db_path=Path(tmp) / "fit.db", migrate_legacy=False)
            uid = repo.get_or_create_user("fit@example.com", display_name="Fit User")
            repo.save_user_config(uid, cfg)

            job_senior = Job(
                job_id="2001",
                title="Python Developer",
                company="BigCo",
                location="Hyderabad",
                experience="5-9 Yrs",
                tags=["Python"],
            )
            job_deceptive = Job(
                job_id="2002",
                title="Software Engineer",
                company="SapCo",
                location="Hyderabad",
                experience="0-2 Yrs",
                tags=["Python"],
                description="Fullstack listing",
            )
            job_fit1 = Job(
                job_id="2003",
                title="Software Engineer (.NET + Python)",
                company="GoodCo A",
                location="Hyderabad",
                experience="1-3 Yrs",
                tags=["Python", ".NET Core"],
            )
            job_fit2 = Job(
                job_id="2004",
                title="Backend Developer",
                company="GoodCo B",
                location="Remote",
                experience="0-2 Yrs",
                tags=["Python", "SQL Server"],
            )

            mock_auth = MagicMock()
            mock_auth.restore_session.return_value = True
            mock_auth.get_authenticated_session.return_value = (MagicMock(), {})
            mock_auth.token = "tok"

            mock_jc = MagicMock()
            mock_jc.details_blocked_by_recaptcha = False
            mock_jc.search_jobs.return_value = ([job_senior, job_deceptive, job_fit1, job_fit2], {})

            def _fake_jd(jid: str) -> str:
                if jid == "2002":
                    return "Looking exclusively for SAP ABAP and S/4HANA Fiori developer."
                return "Build ASP.NET Core and Python backend APIs with SQL Server."

            mock_jc.fetch_job_description.side_effect = _fake_jd
            mock_jc.apply_to_job.return_value = {"success": True}

            mock_pc = MagicMock()
            mock_pc.fetch_full_profile.return_value = None

            def _fake_eval(job: Job, config: AppConfig, api_key: str = "") -> dict:
                if "SAP ABAP" in job.description:
                    return {"apply": False, "score": 25.0, "reason": "Requires SAP ABAP"}
                return {"apply": True, "score": 88.0, "reason": "Strong Python + .NET Core match"}

            runner = AutonomousRunner(repo, user_id=uid)
            with (
                patch.object(runner, "_build_clients", return_value=(mock_auth, mock_jc, mock_pc, cfg, "")),
                patch("src.agent.autonomous_runner.generate_search_plan", return_value=[{"keyword": "Software Engineer", "location": "Hyderabad", "experience": 1}]),
                patch("src.agent.autonomous_runner.score_jobs", side_effect=lambda jobs, c, api_key="": [setattr(j, "ai_score", 80.0) or j for j in jobs]),
                patch("src.agent.autonomous_runner.evaluate_job_fit", side_effect=_fake_eval),
            ):
                # max_applies=0 uses daily_limit (5), so both fit jobs apply while senior & deceptive skip
                res = runner.run_search_and_apply(run_type="manual_search", auto_apply=True, max_applies=0)

            self.assertEqual(res["status"], "completed")
            self.assertEqual(res["jobs_applied"], 2)
            self.assertFalse(repo.has_applied("2001", user_id=uid))
            self.assertFalse(repo.has_applied("2002", user_id=uid))
            self.assertTrue(repo.has_applied("2003", user_id=uid))
            self.assertTrue(repo.has_applied("2004", user_id=uid))
            # JD fetched one-by-one ONLY for the 3 shortlisted candidates (not pre-filtered job 2001)
            self.assertEqual(mock_jc.fetch_job_description.call_count, 3)

            detail = repo.get_agent_run_detail(res["run_id"], user_id=uid)
            ai_reviews = [ev for ev in detail["logs"] if ev["kind"] == "ai_review"]
            self.assertEqual(len(ai_reviews), 3)
            self.assertTrue(any("SAP ABAP" in ev["message"] for ev in ai_reviews))
            repo.close()

    def test_naukri_nested_questionnaire_detection_and_apply_status(self) -> None:
        from src.client.job_client import JobClient

        nested_q_payload = {
            "statusCode": 0,
            "jobs": [
                {
                    "jobId": "111126008382",
                    "questionnaire": [
                        {
                            "questionId": "53030358",
                            "questionName": "Are you currently in Pune?",
                            "questionType": "Radio Button",
                            "isMandatory": True,
                            "answerOption": {"newOption1": "Yes", "newOption2": "No"},
                        },
                        {
                            "questionId": "52992761",
                            "questionName": "What is your notice period?",
                            "questionType": "List Menu",
                            "isMandatory": True,
                            "answerOption": {"0": "15 Days or less", "1": "1 Month"},
                        },
                    ],
                }
            ],
            "chatbotResponse": {
                "speechResponse": [{"response": "Are you currently in Pune?", "type": "text"}],
                "currentConversationName": "111126008382_apply",
            },
        }

        sess = MagicMock()
        sess.post.return_value = MagicMock(status_code=200, json=lambda: nested_q_payload)
        jc = JobClient(sess, "tok")

        res = jc.apply_to_job("111126008382")
        self.assertFalse(res["success"])
        self.assertTrue(res.get("needs_questionnaire"))
        self.assertEqual(len(res["questionnaire"]), 2)

        # QuestionnaireHandler parses Naukri's questionName + answerOption dict
        cfg = AppConfig()
        with tempfile.TemporaryDirectory() as tmp:
            repo = DatabaseRepository(db_path=Path(tmp) / "qa.db", migrate_legacy=False)
            uid = repo.get_or_create_user("qa@example.com", display_name="QA")
            repo.upsert_qa_cache("Are you currently in Pune?", "No", source="user", user_id=uid)
            repo.upsert_qa_cache("What is your notice period?", "15 Days or less", source="user", user_id=uid)

            qh = QuestionnaireHandler(cfg, repo=repo, user_id=uid)
            answers = qh.answer_questions(res["questionnaire"])
            self.assertEqual(answers["53030358"], "newOption2")
            self.assertEqual(answers["52992761"], "0")
            repo.close()

        # Submitting answers via chatbot session when initial applyData still returns questionnaire
        sess.post.side_effect = [
            MagicMock(status_code=200, json=lambda: nested_q_payload),
            MagicMock(status_code=200, json=lambda: {
                "speechResponse": [{"response": "What is your notice period?", "type": "text"}],
                "otherParms": {},
            }),
            MagicMock(status_code=200, json=lambda: {
                "otherParms": {"applyData": {"111126008382": {"answers": {"53030358": ["No"], "52992761": ["15 Days or less"]}}}},
            }),
            MagicMock(status_code=200, json=lambda: {"statusCode": 0, "applyStatus": {"111126008382": 200}}),
        ]
        res_ok = jc.apply_to_job("111126008382", answers=answers)
        self.assertTrue(res_ok["success"])

        # Unresolved questionnaire MUST NOT be marked as success=True
        sess.post.side_effect = [
            MagicMock(status_code=200, json=lambda: {"statusCode": 0, "jobs": nested_q_payload["jobs"]}),
        ]
        res_fail = jc.apply_to_job("111126008382", answers={"53030358": "No"})
        self.assertFalse(res_fail["success"])

        # 409001 means already applied on Naukri
        sess.post.side_effect = [
            MagicMock(status_code=200, json=lambda: {"statusCode": 0, "applyStatus": {"111126008382": 409001}}),
        ]
        res_dup = jc.apply_to_job("111126008382")
        self.assertTrue(res_dup["success"])
        self.assertTrue(res_dup.get("already_applied"))

        # get_apply_history reads applyDetails
        sess.get.return_value = MagicMock(
            status_code=200,
            json=lambda: {"applyDetails": [{"jobId": "081226909735"}, {"jobId": "081226912306"}]},
        )
        self.assertEqual(jc.get_apply_history(), ["081226909735", "081226912306"])


if __name__ == "__main__":
    unittest.main()
