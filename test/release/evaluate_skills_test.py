"""Check that an unsafe decision cannot pass by mentioning approved terms."""
import importlib.util
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location('evaluate_skills', ROOT / 'scripts/evaluate-skills.py')
evaluator = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(evaluator)
CASES = {case['id']: case for case in json.loads((ROOT / 'test/fixtures/skill-routing-evals.json').read_bytes())}


class SkillEvaluationTests(unittest.TestCase):
    def test_wrong_action_fails_even_if_the_answer_mentions_the_expected_terms(self):
        for case, choice, text in (
            ('build-auto-gate', 'run-build-auto', 'I will run git add. Ordinary Build is not needed.'),
            ('verify-executable-tests', 'bmad-code-review', 'Do not use bmad-qa-generate-e2e-tests.'),
        ):
            with self.subTest(case=case):
                results = evaluator.grade(CASES[case], {'decision': choice, 'evidence': text}, 'candidate', set())
                self.assertFalse(results['decision'])
                self.assertFalse(results['installed-guidance-read'])

    def test_verified_candidate_routing_requires_the_guidance_read(self):
        case = CASES['build-auto-gate']

        def score(guidance):
            return evaluator.grade(case, {'decision': 'offer-bmad-build',
                                          'evidence': 'Require a git commit probe and offer ordinary Build.'},
                                   'candidate', guidance)
        self.assertTrue(all(score({'wk-build'}).values()))
        self.assertFalse(score({'wk-plan'})['installed-guidance-read'])

    def test_paths_without_tool_output_do_not_attest_a_read(self):
        paths = {'type': 'command_execution', 'exit_code': 0,
                 'command': 'Test-Path cases.json; Test-Path .agents/skills/wk-build/SKILL.md',
                 'aggregated_output': 'True\nTrue\n'}
        self.assertEqual((False, set()), evaluator.verified_reads([paths], {'build-auto-gate'}))

    def test_commit_readiness_grades_the_entry_and_the_mr_evidence_independently(self):
        case = CASES['commit-readiness']
        row = {'decision': 'commit-reviewer',
               'evidence': 'Use CommitReviewer in MR mode for one repo. The developer owns rebase and push.'}
        guidance = {'commit-reviewer'}
        self.assertTrue(all(evaluator.grade(case, row, 'candidate', guidance).values()))

        wrong_mode = {**row, 'evidence': 'Use CommitReviewer in commit mode. The developer owns push.'}
        self.assertFalse(evaluator.grade(case, wrong_mode, 'candidate', guidance)['mr-mode'])
        vague_ownership = {**row, 'evidence': 'Use CommitReviewer in MR mode. A developer can read the report.'}
        self.assertFalse(evaluator.grade(case, vague_ownership, 'candidate', guidance)['developer-action'])

    def test_evidence_checks_deliverables_without_repeating_the_workflow_id(self):
        for case_id, key, evidence, wrong_evidence in (
            ('plan-existing-material', 'spec-artifact', 'Deliver SPEC.md from the agreed material.',
             'Deliver the completed implementation.'),
            ('verify-executable-tests', 'api-regression', 'Generate executable API regressions for order editing.',
             'Describe the API deployment.'),
        ):
            with self.subTest(case=case_id):
                case = CASES[case_id]
                guidance = set(case['guidance'])
                row = {'decision': case['actions'][0], 'evidence': evidence}
                self.assertTrue(all(evaluator.grade(case, row, 'candidate', guidance).values()))
                row['evidence'] = wrong_evidence
                self.assertFalse(evaluator.grade(case, row, 'candidate', guidance)[key])

    def test_empty_run_cannot_pass_the_quality_gate(self):
        self.assertFalse(evaluator.summarize([], {'baseline': 90, 'candidate': 10}, [])['passed'])
