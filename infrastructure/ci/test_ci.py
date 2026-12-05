"""CI 선택·실행 계약의 stdlib 회귀 테스트. 서비스/DB/컨테이너를 실행하지 않는다."""
import ast
import importlib.util
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location("ci", Path(__file__).with_name("ci.py"))
ci = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(ci)

LANGFUSE_COMPOSE = 'infrastructure/docker-compose.langfuse.yaml'


def read(path):
    return (ci.ROOT / path).read_text()


def service_block(text, name):
    """compose 문자열에서 서비스 하나의 블록(다음 서비스 시작 전까지)을 잘라 낸다."""
    return re.split(r'\n  [a-z][\w-]*:\n', text.split(f'\n  {name}:\n', 1)[1], maxsplit=1)[0]


def nginx_upstream(text, route):
    """nginx location 선택(정확 일치 > 가장 긴 접두)을 흉내 내 route가 가는 proxy_pass 대상을 돌려준다."""
    locations = re.findall(r'location (\^~ |= |)(/\S*) \{([^}]*)\}', text)
    path = route.split('?')[0]
    exact = [body for modifier, prefix, body in locations if modifier == '= ' and path == prefix]
    prefixed = [(prefix, body) for modifier, prefix, body in locations if modifier != '= ' and path.startswith(prefix)]
    body = exact[0] if exact else max(prefixed, key=lambda item: len(item[0]))[1]
    return re.search(r'proxy_pass (\S+);', body)[1]


def workflow_jobs(text):
    """워크플로 문자열의 jobs 아래를 {job id: 본문}으로 자른다(2칸 들여쓴 키만 job이다)."""
    parts = re.split(r'(?m)^  ([a-z][\w-]*):\n', text.split('\njobs:\n', 1)[1])
    return dict(zip(parts[1::2], parts[2::2]))


def workflow_steps(job):
    """job 본문의 steps를 순서대로 돌려준다(항목은 '- ' 뒤의 텍스트, 단계 사이 주석은 앞 단계에 붙는다)."""
    return ('\n' + job.split('\n    steps:\n', 1)[1]).split('\n      - ')[1:]


# 서비스 job의 서비스별 (빌드, 단위, 통합) 단계 명령. 한 러너에서 이 순서로 실행한다.
SERVICE_PHASES = {
    'web': ('lint && pnpm --dir frontend build', 'vitest run src/domain src/data', "vitest run --exclude 'src/domain/**'"),
    'core': ('./gradlew bootJar', './gradlew unitTest', './gradlew integrationTest'),
    'content': ('./gradlew bootJar', './gradlew unitTest', './gradlew integrationTest'),
    'operations': ('./gradlew bootJar', './gradlew unitTest', './gradlew integrationTest'),
    'ai': ('uv lock --check', "pytest -m 'not integration'", 'pytest -m integration'),
}


class SelectionTest(unittest.TestCase):
    def test_expanded_data_paths_select_configuration_without_unrelated_services(self):
        paths = [
            'infrastructure/sample-data/genre-templates/expanded_generate.py',
            'infrastructure/sample-data/genre-templates/expanded_test.py',
            'infrastructure/sample-data/genre-templates/build_traditions.py',
            'infrastructure/sample-data/genre-templates/review/README.md',
            'infrastructure/sample-data/genre-templates/review/full-history/usa/cards-001.json',
            'infrastructure/sample-data/genre-templates/expanded-relations/merge.py',
            'infrastructure/sample-data/genre-templates/expanded-relations/worlds/usa--batch.json',
        ]
        for path in paths:
            with self.subTest(path=path):
                plan = ci.select([path])
                self.assertEqual(([], [], [], True), (plan['unit'], plan['integration'], plan['system'], plan['infra']))

    def test_expanded_runtime_data_preserves_content_selection_and_adds_configuration(self):
        for path in ['backend/content-service/src/main/resources/genre-templates.json',
                     'backend/content-service/src/main/resources/sample-worlds-expanded/manifest.json',
                     'backend/content-service/src/main/resources/sample-worlds-expanded/world-001.json']:
            with self.subTest(path=path):
                baseline = ci.select(['backend/content-service/src/main/resources/application.yaml'])
                baseline['infra'] = True
                self.assertEqual(baseline, ci.select([path]))

    def test_expanded_paths_union_with_other_changes_and_unknown_fallback(self):
        sample = 'infrastructure/sample-data/genre-templates/review/full-myth/a/cards-001.json'
        frontend = 'frontend/src/example.test.ts'
        expected = ci.select([frontend])
        expected['infra'] = True
        self.assertEqual(expected, ci.select([sample, frontend]))
        unknown = 'unregistered-runtime/config.toml'
        self.assertEqual(ci.select([unknown]), ci.select([sample, unknown]))
        self.assertEqual(set(ci.SERVICES), {row['service'] for row in ci.select([sample, unknown])['unit']})
        unknown_sample = 'infrastructure/sample-data/genre-templates/expanded_unregistered.py'
        self.assertEqual(set(ci.SERVICES), {row['service'] for row in ci.select([unknown_sample])['unit']})

    def test_configuration_runs_expanded_data_and_relation_unit_tests(self):
        workflow = (ci.ROOT / '.github/workflows/ci.yml').read_text()
        block = workflow_jobs(workflow)['configuration']
        self.assertIn('python3 -I -m unittest discover -s infrastructure/sample-data/genre-templates -p expanded_test.py -v', block)
        self.assertIn('python3 -I -m unittest discover -s infrastructure/sample-data/genre-templates/expanded-relations -p test_merge.py -v', block)
        # 하이픈 디렉터리는 상위 discover가 찾지 못하므로 시연 세계관 검사를 따로 실행한다.
        self.assertIn("python3 -I -m unittest discover -s infrastructure/sample-data/simulation-demo -p 'test_*.py' -v", block)

    def test_docs_only_has_no_runtime_jobs(self):
        plan = ci.select(["README.md", "frontend/AGENTS.md", "docs/design/design.md"])
        self.assertEqual([], plan["unit"])
        self.assertEqual([], plan["integration"])
        self.assertEqual([], plan["system"])

    def test_agent_tooling_has_no_runtime_jobs(self):
        plan = ci.select([".agent-hooks/guard.py", ".agents/skills/ponytail/SKILL.md",
                          ".claude/settings.json", ".claude/skills", ".codex/hooks.json"])
        self.assertEqual(([], [], [], False), (plan["unit"], plan["integration"], plan["system"], plan["infra"]))

    def test_mobile_app_changes_have_no_runtime_jobs(self):
        plan = ci.select(["mobile/App.tsx"])
        self.assertEqual(([], [], [], False), (plan["unit"], plan["integration"], plan["system"], plan["infra"]))

    def test_mobile_changes_select_only_the_mobile_job(self):
        for path in ["mobile/App.tsx", "mobile/src/bridge.ts", "mobile/package-lock.json", "mobile/app.json"]:
            with self.subTest(path=path):
                self.assertTrue(ci.select([path])["mobile"])
        # 문서·다른 서비스·에이전트 도구만 바뀌면 모바일 job을 돌리지 않는다. 서비스 선택은 그대로다.
        for path in ["mobile/README.md", "docs/architecture.md", "frontend/src/example.test.ts", ".claude/settings.json"]:
            with self.subTest(path=path):
                self.assertFalse(ci.select([path])["mobile"])
        self.assertEqual(ci.select(["frontend/src/example.test.ts"]), {**ci.select(["frontend/src/example.test.ts", "mobile/App.tsx"]), "mobile": False})

    def test_mobile_job_runs_when_everything_is_selected(self):
        self.assertTrue(ci.select([], full=True)["mobile"])  # 기준선이 없는 수동·새 브랜치 실행
        self.assertTrue(ci.select(["unregistered-runtime/config.toml"])["mobile"])  # 모르는 경로는 전체 선택

    def test_auth_change_selects_content_and_web_consumers(self):
        plan = ci.select(["backend/core-service/src/main/kotlin/ai/storyfork/core/auth/service/SessionService.kt"])
        self.assertEqual({"web", "core", "content"}, {row["service"] for row in plan["integration"]})
        core = next(row for row in plan["unit"] if row["service"] == "core")
        self.assertEqual("all", core["scope"])  # 첨부 HTTP·설정 테스트도 Auth를 소비한다.
        self.assertIn("content", plan["system"])

    def test_content_change_includes_attachment_consumers(self):
        plan = ci.select(["backend/core-service/src/main/kotlin/ai/storyfork/core/content/service/ContentService.kt"])
        self.assertIn({"service": "core", "scope": "all"}, plan["integration"])
        self.assertEqual({"web", "core", "ai", "content"}, {row["service"] for row in plan["unit"]})
        self.assertIn("content", plan["system"])

    def test_attachment_runtime_and_migration_paths_conservatively_select_all(self):
        # 새 패키지는 미등록 기능의 보수적 전체 선택을 유지하고, 삭제된 이전 경로도 포함한다.
        for path in [
            "backend/core-service/src/main/kotlin/ai/storyfork/core/attachment/service/AttachmentService.kt",
            "backend/core-service/src/main/kotlin/ai/storyfork/core/attachment/AttachmentConfig.kt",
            "backend/core-service/src/main/kotlin/ai/storyfork/core/attachment/AttachmentProperties.kt",
            "backend/core-service/src/main/kotlin/ai/storyfork/core/attachment/repository/ContentImageRepository.kt",
            "backend/core-service/src/main/kotlin/ai/storyfork/core/settingattachment/service/SettingAttachmentService.kt",
            "backend/core-service/src/main/kotlin/ai/storyfork/core/settingattachment/SettingAttachmentConfig.kt",
            "backend/core-service/src/main/kotlin/ai/storyfork/core/contentimage/service/ContentImageService.kt",
            "backend/core-service/src/main/resources/db/migration/settingattachment/V1__setting_attachment.sql",
            "backend/core-service/src/main/resources/db/migration/contentimage/V1__content_image.sql",
        ]:
            with self.subTest(path=path):
                plan = ci.select([path])
                self.assertIn({"service": "core", "scope": "all"}, plan["integration"])
                self.assertEqual({"web", "core", "ai", "content"}, {row["service"] for row in plan["unit"]})
                self.assertEqual(ci.SCENARIOS, plan["system"])

    def test_attachment_test_change_selects_core_without_system(self):
        # 이동된 테스트와 삭제된 이전 테스트 경로 모두 Core 전체, 시스템 미선택이다.
        for path in [
            "backend/core-service/src/test/kotlin/ai/storyfork/core/attachment/AttachmentServiceTest.kt",
            "backend/core-service/src/test/kotlin/ai/storyfork/core/attachment/AttachmentConfigTest.kt",
            "backend/core-service/src/test/kotlin/ai/storyfork/core/attachment/SettingAttachmentHttpTest.kt",
            "backend/core-service/src/test/kotlin/ai/storyfork/core/settingattachment/SettingAttachmentHttpTest.kt",
        ]:
            with self.subTest(path=path):
                plan = ci.select([path])
                self.assertEqual([{"service": "core", "scope": "all"}, {"service": "content", "scope": "all"}], plan["unit"])
                self.assertEqual(plan["unit"], plan["integration"])
                self.assertEqual([], plan["system"])

    def test_operations_changes_select_only_its_unit_and_integration_tests(self):
        for suffix in ("build.gradle", "src/main/resources/application.properties",
                       "src/main/kotlin/ai/storyfork/operations/security/OperationsSecurityConfig.kt",
                       "src/main/kotlin/ai/storyfork/operations/notice/service/NoticeService.kt",
                       "src/main/kotlin/ai/storyfork/operations/event/service/EventService.kt",
                       "src/main/kotlin/ai/storyfork/operations/inquiry/service/InquiryService.kt",
                       "src/test/kotlin/ai/storyfork/operations/security/OperationsSecurityIntegrationTest.kt",
                       "src/main/resources/db/migration/operations/V3__inquiries.sql",
                       "gradlew", "gradle/wrapper/gradle-wrapper.jar"):
            with self.subTest(path=suffix):
                plan = ci.select([f"backend/operations-service/{suffix}"])
                self.assertEqual([{"service": "operations", "scope": "all"}], plan["unit"])
                self.assertEqual(plan["unit"], plan["integration"])
                self.assertEqual([], plan["system"])
                self.assertFalse(plan["infra"])

    def test_operations_ci_runs_native_gradle_and_isolated_postgres(self):
        job = workflow_jobs((ci.ROOT / ".github/workflows/ci.yml").read_text())["service"]
        java_condition = "matrix.service == 'core' || matrix.service == 'content' || matrix.service == 'operations'"
        self.assertIn(java_condition, job)
        operations = [step for step in workflow_steps(job) if "if: ${{ matrix.service == 'operations' }}" in step]
        for task in ("bootJar", "unitTest", "integrationTest"):
            with self.subTest(task=task):
                step = next(step for step in operations if f"run: ./gradlew {task} --no-daemon" in step)
                self.assertIn("working-directory: backend/operations-service", step)
        self.assertIn(f"({java_condition}) && 'postgres:17-alpine'", job)
        self.assertIn("TEST_OPERATIONS_DATABASE_URL: jdbc:postgresql://127.0.0.1:5432/storyfork_test", job)
        self.assertIn("TEST_OPERATIONS_DATABASE_USER: content_test", job)
        self.assertIn('TEST_OPERATIONS_DATABASE_PASSWORD: ""', job)
        self.assertIn("backend/operations-service/build/test-results", job)
        for tier in ("unit", "integration"):
            self.assertEqual(set(ci.SERVICES), {row["service"] for row in ci.select([], full=True)[tier]})

    def test_content_runtime_selects_its_integration_and_current_consumers(self):
        plan = ci.select(["backend/content-service/src/main/kotlin/ai/storyfork/content/work/service/WorkService.kt"])
        self.assertEqual({"web", "core", "ai", "content"}, {r["service"] for r in plan["integration"]})
        self.assertIn("content", plan["system"])
        self.assertNotIn("operations", {r["service"] for r in plan["unit"]})

    def test_content_test_only_does_not_launch_system_or_other_services(self):
        plan = ci.select(["backend/content-service/src/test/kotlin/ai/storyfork/content/world/WorldServiceTest.kt"])
        self.assertEqual([{"service": "content", "scope": "all"}], plan["unit"])
        self.assertEqual(plan["unit"], plan["integration"])
        self.assertEqual([], plan["system"])

    def test_ai_contract_selects_core_web_and_system(self):
        plan = ci.select(["backend/ai-service/app/generation/router.py"])
        self.assertEqual({"web", "core", "ai", "content"}, {r["service"] for r in plan["unit"]})
        self.assertIn("ai", plan["system"])

    def test_core_ai_contract_selects_provider_regressions(self):
        for path in [
            'backend/core-service/src/main/kotlin/ai/storyfork/core/_common/ai_config/AiServiceClientConfig.kt',
            'backend/core-service/src/main/kotlin/ai/storyfork/core/_health_ai_service/client/AiServiceHealthClient.kt',
        ]:
            with self.subTest(path=path):
                self.assertIn({'service': 'ai', 'scope': 'all'}, ci.select([path])['integration'])

    def test_service_tests_do_not_launch_system(self):
        plan = ci.select(["backend/core-service/src/test/kotlin/ai/storyfork/core/content/ContentPostgresTest.kt"])
        self.assertEqual([{"service": "core", "scope": "all"}, {"service": "content", "scope": "all"}], plan["integration"])
        self.assertEqual([], plan["system"])

    def test_shared_unknown_and_dependency_changes_fail_safe(self):
        for path in ["backend/core-service/build.gradle", "backend/core-service/src/main/kotlin/new/Feature.kt",
                     "backend/core-service/src/main/kotlin/ai/storyfork/core/auth/config/AuthSecurityConfig.kt",
                     "backend/core-service/src/main/kotlin/ai/storyfork/core/content/config/ContentConfig.kt"]:
            with self.subTest(path=path):
                plan = ci.select([path])
                self.assertIn({"service": "core", "scope": "all"}, plan["unit"])
                self.assertTrue(plan["system"])
        for path in ["infrastructure/ci/ci.py", ".github/workflows/ci.yml", "new-runtime-config.toml"]:
            with self.subTest(path=path):
                self.assertEqual({"web", "core", "ai", "content", "operations"},
                                 {r["service"] for r in ci.select([path])["unit"]})

    def test_manual_and_missing_push_base_run_full_safely(self):
        self.assertEqual(5, len(ci.select([], full=True)["unit"]))
        self.assertIsNone(ci.comparison_base("workflow_dispatch", {}))
        self.assertIsNone(ci.comparison_base("push", {"before": "0" * 40}))

    def test_pr_uses_merge_base_and_push_uses_before(self):
        sha = "a" * 40
        with patch.object(ci, "git", return_value="b" * 40) as git:
            self.assertEqual("b" * 40, ci.comparison_base("pull_request", {"pull_request": {"base": {"sha": sha}}}))
            git.assert_called_with("merge-base", sha, "HEAD")
        with patch.object(ci, "git", return_value=sha):
            self.assertEqual(sha, ci.comparison_base("push", {"before": sha}))

    def test_deleted_and_renamed_paths_remain_in_selection(self):
        # --no-renames yields both deleted old and added new paths, not just the new name.
        with patch.object(ci, "git", return_value="backend/core-service/src/main/kotlin/ai/storyfork/core/auth/Old.kt\0frontend/src/New.ts\0") as git:
            paths = ci.changed_paths("a" * 40)
            self.assertIn("--no-renames", git.call_args.args)
            plan = ci.select(paths)
            self.assertIn("content", plan["system"])
            self.assertIn({"service": "web", "scope": "all"}, plan["unit"])

    def test_workflow_calls_standard_frameworks_without_a_runner_layer(self):
        workflow = (ci.ROOT / '.github/workflows/ci.yml').read_text()
        for command in ['pnpm exec vitest run src/domain src/data src/index-html.test.js',
                        'pnpm exec vitest run --exclude', './gradlew unitTest',
                        './gradlew integrationTest', "pytest -m 'not integration'",
                        'pytest -m integration', 'pytest infrastructure/system']:
            with self.subTest(command=command):
                self.assertIn(command, workflow)
        self.assertNotIn('ci.py run', workflow)
        self.assertNotIn('--passWithNoTests', workflow)
        self.assertFalse(hasattr(ci, 'command'))
        self.assertIn('CONFIGURATION_NEEDED:', workflow)
        configuration = workflow_jobs(workflow)['configuration']
        self.assertIn('python3 -I -m unittest discover -s infrastructure/tests -p test_attachment_environment.py -v', configuration)
        self.assertIn("python3 -I -m unittest discover -s infrastructure/sample-data -p 'test_*.py' -v", configuration)
        self.assertIn('python3 -I -m unittest discover -s infrastructure/sample-data/genre-templates -p test_traditions.py -v', configuration)

    def test_service_job_builds_then_runs_unit_then_integration_on_one_runner(self):
        jobs = workflow_jobs((ci.ROOT / '.github/workflows/ci.yml').read_text())
        self.assertFalse({'unit', 'integration'} & set(jobs))  # 두 matrix job은 서비스별 한 job으로 합쳤다
        job = jobs['service']
        self.assertIn('\n    needs: changes\n', job)  # 서비스끼리는 서로 기다리지 않고 병렬이다
        self.assertIn("if: ${{ needs.changes.outputs.service_needed == 'true' }}", job)
        self.assertIn('matrix: ${{ fromJSON(needs.changes.outputs.service) }}', job)
        self.assertIn('fail-fast: false', job)
        steps = workflow_steps(job)
        for service, commands in SERVICE_PHASES.items():
            mine = [step for step in steps if f"matrix.service == '{service}'" in step]
            with self.subTest(service=service):
                for command in commands:
                    self.assertTrue(any(command in step for step in mine), command)
                positions = [next(index for index, step in enumerate(mine) if command in step) for command in commands]
                self.assertEqual(sorted(set(positions)), positions)  # 빌드 → 단위 → 통합, 서로 다른 단계

    def test_mobile_job_typechecks_then_runs_unit_tests_only_when_selected(self):
        jobs = workflow_jobs(read('.github/workflows/ci.yml'))
        self.assertIn('mobile: ${{ steps.plan.outputs.mobile }}', jobs['changes'])
        job = jobs['mobile']
        self.assertIn('\n    needs: changes\n', job)  # 서비스 job과 병렬이다
        self.assertIn("if: ${{ needs.changes.outputs.mobile == 'true' }}", job)
        commands = [re.search(r'(?m)^\s*run: (.*)$', step)[1] for step in workflow_steps(job) if re.search(r'(?m)^\s*run: ', step)]
        self.assertEqual(['npm ci', 'npx tsc --noEmit', 'npm test'], commands)  # 설치 → 타입 검사 → 단위 테스트
        for step in workflow_steps(job):
            if 'run: ' in step:
                self.assertIn('working-directory: mobile', step)
        self.assertNotIn('continue-on-error', job)

    def test_integration_steps_do_not_run_after_a_failed_unit_step(self):
        job = workflow_jobs((ci.ROOT / '.github/workflows/ci.yml').read_text())['service']
        self.assertNotIn('continue-on-error', job)
        for service, phases in SERVICE_PHASES.items():
            for step in workflow_steps(job):
                if phases[2] in step and f"matrix.service == '{service}'" in step:
                    with self.subTest(service=service, step=step.split('\n', 1)[0]):
                        condition = re.search(r'(?m)^\s*if: (.*)$', step)[1]
                        self.assertNotRegex(condition, r'always\(\)|failure\(\)|cancelled\(\)')

    def test_system_waits_for_service_jobs_and_required_aggregates_every_job(self):
        jobs = workflow_jobs((ci.ROOT / '.github/workflows/ci.yml').read_text())
        system = jobs['system']
        self.assertIn('needs: [changes, service, configuration]', system)
        for prerequisite in ['changes', 'service']:
            self.assertIn(f"needs.{prerequisite}.result == 'success'", system)
        required = jobs['required']
        self.assertIn('if: ${{ always() }}', required)
        # 모든 job을 집계한다(새 job을 더하고 빠뜨리면 이 시험이 실패한다).
        self.assertEqual(set(jobs) - {'required'}, set(re.search(r'needs: \[(.*)\]', required)[1].split(', ')))
        for tier, output in (('SERVICE', 'service_needed'), ('SYSTEM', 'system_needed'), ('CONFIGURATION', 'infra'), ('MOBILE', 'mobile')):
            self.assertIn(f'{tier}_NEEDED: ${{{{ needs.changes.outputs.{output} }}}}', required)

    def test_ci_has_no_publish_or_deploy_and_cancels_superseded_runs(self):
        # 게시·배포는 별도 CD 워크플로(publish-images.yml)가 CI 성공 뒤에 맡는다. CI에는 게시·배포 권한이 없다.
        workflow = (ci.ROOT / '.github/workflows/ci.yml').read_text()
        self.assertTrue({'publish', 'deploy'}.isdisjoint(workflow_jobs(workflow)))
        for permission in ('packages: write', 'id-token: write'):
            self.assertNotIn(permission, workflow)
        # 같은 ref의 새 push는 진행 중인 CI를 취소한다. 취소된 run은 성공이 아니므로 CD를 시작하지 않는다.
        self.assertIn('\nconcurrency:\n  group: ${{ github.workflow }}-${{ github.ref }}\n  cancel-in-progress: true\n', workflow)

    def test_cd_starts_only_after_a_successful_ci_run_and_owns_the_publish_permissions(self):
        source = (ci.ROOT / '.github/workflows/publish-images.yml').read_text()
        triggers = source.split('\non:\n', 1)[1].split('\npermissions:\n', 1)[0]
        # develop(개발 서버)과 main(시연 서버, #919)의 성공한 CI만 받는다.
        self.assertIn('  workflow_run:\n    workflows: [CI]\n    branches: [develop, main]\n    types: [completed]\n  workflow_dispatch:\n', triggers)
        self.assertNotIn('pull_request', triggers)
        self.assertRegex((ci.ROOT / '.github/workflows/ci.yml').read_text(), r'(?m)^name: CI$')  # workflow_run이 이 이름으로 CI를 찾는다
        jobs = workflow_jobs(source)
        condition = re.search(r'(?m)^    if: (.*)$', jobs['publish'])[1]
        self.assertIn("github.event.workflow_run.conclusion == 'success'", condition)
        self.assertIn("github.event.workflow_run.head_branch == 'develop'", condition)
        self.assertIn("github.event.workflow_run.head_branch == 'main'", condition)
        self.assertIn('github.event.workflow_run.head_repository.full_name == github.repository', condition)
        self.assertEqual({'publish'}, {name for name, body in jobs.items() if 'packages: write' in body})
        self.assertEqual({'deploy', 'deploy-demo'}, {name for name, body in jobs.items() if 'id-token: write' in body})
        # 브랜치마다 다른 서버라 줄은 브랜치별로 세우고, 진행 중인 배포는 취소하지 않는다.
        self.assertIn('\nconcurrency:\n  group: storyfork-${{ github.event.workflow_run.head_branch || github.ref_name }}-cd\n  cancel-in-progress: false\n', source)

    def test_main_deploys_only_to_the_demo_server_with_main_images(self):
        # #919: main은 시연 EC2(prod + demo)와 S3·CloudFront로, develop은 기존 개발 서버로만 간다.
        jobs = workflow_jobs((ci.ROOT / '.github/workflows/publish-images.yml').read_text())
        self.assertIn("if: ${{ needs.publish.result == 'success' && needs.publish.outputs.branch == 'develop' }}", jobs['deploy'])
        demo = jobs['deploy-demo']
        self.assertIn("if: ${{ needs.publish.result == 'success' && needs.publish.outputs.branch == 'main' }}", demo)
        self.assertIn('environment: production-cd', demo)
        self.assertIn('image=ghcr.io/sknetworks-family-aicamp/storyfork-${pair%%=*}:main', demo)
        self.assertNotIn(':develop', demo)
        for compose in ('yaml', 'prod.yaml', 'demo.yaml', 'local.yaml', 'langfuse.yaml'):
            self.assertIn(f'"$(< infrastructure/docker-compose.{compose})"', demo)
        self.assertIn('docker compose -f docker-compose.yaml -f docker-compose.prod.yaml -f docker-compose.demo.yaml --env-file .env', demo)
        self.assertNotIn('> .env', demo)  # 서버 .env(비밀값)는 덮어쓰지 않는다
        # 서버 .env가 프로젝트 이름을 바꿔 두 번째 스택을 띄우지 못하게 하고, 프런트 값이 비면 서버를 건드리기 전에 멈춘다.
        self.assertIn('COMPOSE_PROJECT_NAME=storyfork-production', demo)
        self.assertLess(demo.index(': "${DEMO_SSH_HOST:?}" "${DEMO_S3_BUCKET:?}" "${DEMO_CLOUDFRONT_ID:?}"'), demo.index("'bash -se'"))
        # 새 migration 전에 옛 writer를 멈추고(develop 배포와 같다), web의 nginx는 백엔드 주소를 시작할 때 고정하므로 마지막에 재시작한다.
        stop = demo.index('dc stop web core-service content-service operations-service')
        self.assertLess(demo.index('[[ "$(tree_of "$image")" == "$tree" ]] || deny'), stop)
        self.assertLess(stop, demo.index('dc up -d --no-build --pull missing --wait'))
        self.assertLess(demo.index('dc up -d --no-build --pull missing --wait'), demo.index('dc restart web'))
        # AWS 로그인은 서버를 건드리기 전에 실패하도록 SSH보다 먼저, 프론트는 서버 갱신 뒤에 올린다(AWS 키 없이 OIDC 역할).
        self.assertLess(demo.index('aws-actions/configure-aws-credentials@'), demo.index("'bash -se'"))
        self.assertLess(demo.index("'bash -se'"), demo.index('aws s3 sync'))
        # 새 assets를 다 올린 뒤에 index.html을 마지막에 한 번 올린다.
        self.assertIn('aws s3 sync "$scratch/site/" "s3://$DEMO_S3_BUCKET/" --exclude index.html', demo)
        self.assertLess(demo.index('aws s3 sync'), demo.index('aws s3 cp "$scratch/site/index.html"'))
        self.assertIn('storyfork-web:tree-$tree', demo)
        self.assertIn('role-to-assume: ${{ secrets.DEMO_AWS_ROLE_ARN }}', demo)
        self.assertIn('mask-aws-account-id: true', demo)
        # 공개 실행 로그에 서버 IP·버킷·배포 ID·역할 ARN이 찍히지 않도록 시크릿으로만 받는다.
        for name in ('DEMO_SSH_HOST', 'DEMO_S3_BUCKET', 'DEMO_CLOUDFRONT_ID', 'DEMO_AWS_ROLE_ARN'):
            self.assertNotIn(f'vars.{name}', demo)
            self.assertIn(f'secrets.{name}', demo)
        self.assertIn('aws cloudfront create-invalidation', demo)
        self.assertNotIn('AWS_SECRET_ACCESS_KEY', demo)

    def test_gradle_cache_is_keyed_per_service(self):
        # setup-java 기본 키는 전 서비스의 *.gradle*을 한데 해시해 core·content·operations가 한 캐시를 나눠 쓴다.
        # 먼저 저장한 서비스 것만 남아 나머지는 복원에 성공하고도 Maven Central에서 다시 받다 429로 실패한다.
        steps = [step for step in read('.github/workflows/ci.yml').split('\n      - ')
                 if 'uses: actions/setup-java@' in step and 'cache: gradle' in step]
        self.assertTrue(steps, 'Gradle 캐시를 쓰는 setup-java 단계를 찾지 못했다')
        directories = {'core': 'core-service', 'content': 'content-service', 'operations': 'operations-service'}
        for step in steps:
            block = re.search(r'cache-dependency-path: \|\n((?: {12}.*\n?)+)', step)
            patterns = [line.strip() for line in block[1].splitlines()] if block else []
            for service, directory in directories.items():
                with self.subTest(service=service):
                    owners = {file.relative_to(ci.ROOT).parts[:2] for pattern in patterns
                              for file in ci.ROOT.glob(pattern.replace('${{ matrix.service }}', service))}
                    self.assertEqual({('backend', directory)}, owners)

    def test_required_rejects_cancelled_and_unexpected_skips(self):
        ci.check_results({"service": "skipped", "system": "skipped"}, set())
        for job in ["changes", "configuration", "service", "system", "mobile"]:
            ci.check_results({job: "success"}, {job})
            for result in ["failure", "cancelled", "skipped", "unknown"]:
                with self.subTest(job=job, result=result), self.assertRaises(SystemExit):
                    ci.check_results({job: result}, {job})
            with self.subTest(job=job), self.assertRaises(SystemExit):
                ci.check_results({}, {job})

    def test_required_action_expects_the_service_job_the_plan_selected(self):
        def required(service_result, **needed):
            needs = {"changes": {"result": "success"}, "service": {"result": service_result}}
            env = {**os.environ, "NEEDS": json.dumps(needs), "SERVICE_NEEDED": "false", "SYSTEM_NEEDED": "false",
                   "CONFIGURATION_NEEDED": "false", "MOBILE_NEEDED": "false", **needed}
            return subprocess.run([sys.executable, "-I", ci.__file__, "required"], env=env, capture_output=True).returncode
        self.assertEqual(0, required("success", SERVICE_NEEDED="true"))
        self.assertNotEqual(0, required("skipped", SERVICE_NEEDED="true"))  # 선택된 서비스가 안 돌았으면 거부
        self.assertNotEqual(0, required("failure", SERVICE_NEEDED="true"))
        self.assertEqual(0, required("skipped"))  # 선택 안 된 서비스의 의도적 skip은 허용
        self.assertNotEqual(0, required("success", MOBILE_NEEDED="true"))  # 선택된 모바일 job 결과가 없으면 거부



class PlanGitTest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='ci-plan-')
        self.addCleanup(scratch.cleanup)
        self.repo = Path(scratch.name)
        self.git('init', '-q')

    def git(self, *args):
        return subprocess.check_output([
            'git', '-c', 'core.hooksPath=/dev/null', '-c', 'user.name=CI Test',
            '-c', 'user.email=ci@example.invalid', *args,
        ], cwd=self.repo, text=True).strip()

    def commit(self, name, text):
        (self.repo / name).write_text(text)
        self.git('add', name)
        self.git('commit', '-qm', 'test fixture')
        return self.git('rev-parse', 'HEAD')

    def plan(self, event, payload):
        event_path = self.repo / 'event.json'
        event_path.write_text(json.dumps(payload))
        return subprocess.run([
            sys.executable, '-I', '-c',
            'import runpy, sys; from pathlib import Path; '
            'ns = runpy.run_path(sys.argv[1]); main = ns["main"]; '
            'main.__globals__["ROOT"] = Path(sys.argv[2]); '
            'sys.argv = [sys.argv[1], "plan"]; main()',
            str(Path(ci.__file__).resolve()), str(self.repo),
        ], text=True, capture_output=True, env={**os.environ,
            'GITHUB_EVENT_NAME': event, 'GITHUB_EVENT_PATH': str(event_path),
            'GITHUB_OUTPUT': str(self.repo / 'output'),
        })

    def test_known_baseline_reports_whitespace_location_and_fails(self):
        base = self.commit('clean.txt', 'clean\n')
        self.commit('bad.txt', 'bad \n')
        result = self.plan('push', {'before': base})
        self.assertNotEqual(0, result.returncode)
        self.assertIn('bad.txt:1: trailing whitespace.', result.stdout)

    def test_missing_baseline_checks_parent_but_selects_all_tests(self):
        self.commit('legacy.txt', 'legacy \n')
        self.commit('clean.txt', 'clean\n')
        for event, payload in [
            ('workflow_dispatch', {}), ('push', {'before': '0' * 40}),
            ('push', {'before': 'a' * 40}),
            ('pull_request', {'pull_request': {'base': {'sha': 'a' * 40}}}),
        ]:
            with self.subTest(event=event, payload=payload):
                result = self.plan(event, payload)
                self.assertEqual(0, result.returncode, result.stdout + result.stderr)
                plan = json.loads(result.stdout)
                self.assertIsNone(plan['base'])
                self.assertEqual(set(ci.SERVICES), {row['service'] for row in plan['unit']})
                self.assertEqual(set(ci.SERVICES), {row['service'] for row in plan['integration']})
                self.assertEqual(ci.SCENARIOS, plan['system'])
                self.assertTrue(plan['infra'])
        self.commit('new.txt', 'new \n')
        result = self.plan('workflow_dispatch', {})
        self.assertNotEqual(0, result.returncode)
        self.assertIn('new.txt:1: trailing whitespace.', result.stdout)
        self.assertNotIn('legacy.txt:1: trailing whitespace.', result.stdout)

    def test_initial_commit_checks_against_empty_tree(self):
        self.commit('initial.txt', 'initial \n')
        result = self.plan('push', {'before': '0' * 40})
        self.assertNotEqual(0, result.returncode)
        self.assertIn('initial.txt:1: trailing whitespace.', result.stdout)

    def test_plan_outputs_one_service_matrix_for_the_service_job(self):
        def outputs():
            return dict(line.split('=', 1) for line in (self.repo / 'output').read_text().splitlines())
        base = self.commit('clean.txt', 'clean\n')
        self.commit('README.md', 'docs only\n')
        result = self.plan('push', {'before': base})
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual(('false', {'include': []}), (outputs()['service_needed'], json.loads(outputs()['service'])))
        (self.repo / 'output').unlink()
        result = self.plan('workflow_dispatch', {})
        self.assertEqual(0, result.returncode, result.stdout + result.stderr)
        self.assertEqual({'include': json.loads(result.stdout)['unit']}, json.loads(outputs()['service']))
        self.assertEqual('true', outputs()['service_needed'])
        self.assertEqual(','.join(ci.SCENARIOS), outputs()['system'])
        # 단위·통합 행렬은 서비스 job 하나로 합쳤으므로 따로 내보내지 않는다.
        self.assertTrue(set(outputs()).isdisjoint({'unit', 'unit_needed', 'integration', 'integration_needed'}))


class ComposeSplitTest(unittest.TestCase):
    def test_core_service_identity_and_health_consumer_use_the_new_name(self):
        core = ci.ROOT / 'backend/core-service'
        self.assertTrue(core.is_dir())
        self.assertFalse((ci.ROOT / 'backend/core-api').exists())
        self.assertIn("rootProject.name = 'storyfork-core-service'", (core / 'settings.gradle').read_text())
        self.assertIn('spring.application.name=storyfork-core-service', (core / 'src/main/resources/application.properties').read_text())
        health = read('frontend/src/data/api/fetchCoreApiHealth.ts')
        self.assertIn("fetchHealth('/api/v1/health', 'storyfork-core-service'", health)
        for path in ('infrastructure/docker-compose.yaml', 'infrastructure/docker-compose.local.yaml',
                     'infrastructure/docker-compose.dev.yaml', 'infrastructure/docker-compose.prod.yaml',
                     'infrastructure/docker-compose.demo.yaml'):
            self.assertIn('\n  core-service:\n', read(path), path)
        for path in ('frontend/nginx.conf', 'infrastructure/nginx.dev.conf'):
            self.assertIn('proxy_pass http://core-service:8080;', read(path), path)

    def test_root_compose_includes_isolated_local_source_build(self):
        root = ci.ROOT / 'compose.yaml'
        self.assertTrue(root.is_file(), 'Bare docker compose needs a root compose.yaml')
        source = root.read_text()
        self.assertIn('name: storyfork-local', source)
        self.assertIn('include:', source)
        for name in ('docker-compose.yaml', 'docker-compose.local.yaml'):
            self.assertIn('./infrastructure/' + name, source)
        local = (ci.ROOT / 'infrastructure/docker-compose.local.yaml').read_text()
        self.assertIn('name: storyfork-local', local)
        self.assertNotIn('name: storyfork-dev\n', local)
        self.assertNotIn('external:', local)
        self.assertNotIn('env_file:', source + local)
        for context in ('../frontend', '../backend/core-service', '../backend/content-service', '../backend/ai-service'):
            self.assertIn('context: ' + context, local)
            self.assertTrue((ci.ROOT / 'infrastructure' / context / 'Dockerfile').is_file())
        for port in ('${WEB_PORT:-5173}:80', '${CORE_API_PORT:-8080}:8080',
                     '${CONTENT_SERVICE_PORT:-8081}:8081', '${DATABASE_PORT:-5432}:5432',
                     '${CORE_MAILPIT_SMTP_PORT:-1025}:1025', '${CORE_MAILPIT_WEB_PORT:-8025}:8025'):
            self.assertIn('127.0.0.1:' + port, local)
        self.assertIn('core-postgres:/var/lib/postgresql/data', local)
        self.assertIn('CORE_SMTP_HOST: mailpit', local)
        self.assertIn('AUTH_COOKIE_SECURE: ${AUTH_COOKIE_SECURE:-false}', local)

    def test_production_uses_main_images_and_explicit_external_settings(self):
        source = (ci.ROOT / 'infrastructure/docker-compose.prod.yaml').read_text()
        self.assertIn('name: storyfork-production', source)
        for service in ('web', 'core-service', 'content-service', 'ai-service'):
            self.assertIn(f'image: ghcr.io/sknetworks-family-aicamp/storyfork-{service}:main', source)
        for forbidden in ('build:', 'volumes:', '  postgres:', '  mailpit:', 'env_file:', ':develop', 'PROD_'):
            self.assertNotIn(forbidden, source)
        # Production receives a separate external JDBC address for each owner.
        for variable in ('CORE_DATABASE_URL', 'CONTENT_DATABASE_URL', 'OPERATIONS_DATABASE_URL',
                         'DATABASE_USER', 'DATABASE_PASSWORD',
                         'CORE_SMTP_HOST', 'CORE_SMTP_PORT', 'AUTH_PUBLIC_ORIGIN', 'AUTH_MAIL_FROM',
                         'AUTH_JWT_SECRET', 'CONTENT_CORE_AUTH_TOKEN', 'INTERNAL_TOKEN', 'OPERATIONS_SERVICE_TOKEN',
                         'WEB_PORT'):
            self.assertIn('${' + variable + ':?', source)
        self.assertIn('AUTH_COOKIE_SECURE: "true"', source)
        self.assertIn('127.0.0.1:${WEB_PORT:?', source)
        # Base interpolation must not demand local secrets before prod overrides can apply.
        base = (ci.ROOT / 'infrastructure/docker-compose.yaml').read_text()
        self.assertNotIn(':?', base)
        dev = (ci.ROOT / 'infrastructure/docker-compose.dev.yaml').read_text()
        for service in ('web', 'core-service', 'content-service', 'ai-service'):
            self.assertIn(f'image: ghcr.io/sknetworks-family-aicamp/storyfork-{service}:develop', dev)
        for variable in ('DATABASE_USER', 'DATABASE_PASSWORD', 'AUTH_JWT_SECRET'):
            self.assertIn('${' + variable + ':?', dev)
        self.assertNotIn('build:', dev)
        self.assertIn('  postgres:', dev)
        self.assertIn('  mailpit:', dev)
        self.assertEqual(4, dev.count('file: ${CD_LOCAL_COMPOSE_FILE:-docker-compose.local.yaml}'))
        for service in ('  neo4j:', '  rabbitmq:'):
            self.assertIn(service, dev)
        self.assertEqual(3, dev.count('ports: !reset []'))
        for service, database in (('core-service', 'storyfork_core'), ('content-service', 'storyfork_content'),
                                  ('operations-service', 'storyfork_operation')):
            self.assertIn(f'DATABASE_URL: jdbc:postgresql://postgres:5432/{database}', service_block(dev, service))
        self.assertIn('CORE_SMTP_HOST: mailpit', dev)
        self.assertNotIn('${DATABASE_URL', dev)
        self.assertIn('  core-postgres:', dev)
        self.assertNotIn('external:', dev)
        workflow = (ci.ROOT / '.github/workflows/publish-images.yml').read_text()
        self.assertIn('COMPOSE_LOCAL_YAML', workflow)
        self.assertIn("if: ${{ needs.publish.result == 'success' && needs.publish.outputs.branch == 'develop' }}", workflow)

    def test_database_topology_is_isolated_for_local_dev_demo_and_ci(self):
        base = read('infrastructure/docker-compose.yaml')
        local = read('infrastructure/docker-compose.local.yaml')
        dev = read('infrastructure/docker-compose.dev.yaml')
        prod = read('infrastructure/docker-compose.prod.yaml')
        demo = read('infrastructure/docker-compose.demo.yaml')
        ci_overlay = read('infrastructure/ci/compose.test.yaml')
        for database in ('storyfork_core', 'storyfork_content', 'storyfork_operation', 'storyfork_ai', 'langfuse'):
            self.assertIn(f'CREATE DATABASE {database};', base)
        self.assertIn('target: /docker-entrypoint-initdb.d/01-databases.sql', service_block(local, 'postgres'))
        self.assertIn('service: postgres', service_block(dev, 'postgres'))
        for source in (local, dev):
            self.assertIn('postgres:\n        condition: service_healthy', service_block(source, 'ai-service'))
        instance = service_block(demo, 'postgres')
        self.assertIn('service: postgres', instance)
        self.assertIn('restart: unless-stopped', instance)
        self.assertIn('ports: !reset []', instance)
        self.assertNotIn('configs: !reset', instance)
        self.assertIn('  core-postgres:', demo)
        for service, owner, database in (('core-service', 'CORE', 'storyfork_core'),
                                         ('content-service', 'CONTENT', 'storyfork_content'),
                                         ('operations-service', 'OPERATIONS', 'storyfork_operation')):
            for source in (local, dev):
                self.assertIn(f'DATABASE_URL: jdbc:postgresql://postgres:5432/{database}', service_block(source, service))
            self.assertIn(f'DATABASE_URL: ${{{owner}_DATABASE_URL:?', service_block(prod, service))
            self.assertIn(f'DATABASE_URL: jdbc:postgresql://postgres:5432/{database}', service_block(demo, service))
            self.assertIn('postgres:\n        condition: service_healthy', service_block(demo, service))
            self.assertNotIn('DATABASE_URL:', service_block(ci_overlay, service))
        self.assertNotIn('  postgres-core:', demo)
        self.assertNotIn('  postgres-content:', demo)
        self.assertNotIn('  postgres-operations:', demo)
        self.assertIn('@postgres:5432/storyfork_ai', service_block(demo, 'ai-worker'))
        for service in ('ai-service', 'ai-jobs-worker'):
            self.assertIn('environment: *demo-ai-db', service_block(demo, service))
        self.assertIn('postgres:\n        condition: service_healthy', service_block(demo, 'ai-service'))
        self.assertIn('@postgres:5432/langfuse', service_block(demo, 'langfuse-web'))
        self.assertIn('environment: *demo-langfuse-db', service_block(demo, 'langfuse-worker'))
        for service in ('langfuse-web', 'langfuse-worker'):
            self.assertIn('postgres:\n        condition: service_healthy', service_block(demo, service))
        self.assertNotIn('configs: !reset', service_block(ci_overlay, 'postgres'))

    def test_dev_and_langfuse_services_cap_container_logs(self):
        # 기본 json-file 로그에는 크기 제한이 없어 ClickHouse 로그가 디스크를 71GB까지 채운 적이 있다. 모든 서비스가 같은 제한을 쓴다.
        for name, anchor in (('docker-compose.dev.yaml', 'logging'), ('docker-compose.langfuse.yaml', 'langfuse-logging')):
            text = read('infrastructure/' + name)
            self.assertIn(f'x-{anchor}: &{anchor}\n  driver: json-file\n  options:\n    max-size: "10m"\n    max-file: "3"\n', text)
            services = '\n' + text.split('\nservices:\n', 1)[1].split('\nvolumes:\n', 1)[0] + '\n'
            names = re.findall(r'(?m)^  ([a-z][\w-]*):$', services)
            self.assertGreater(len(names), 3)
            for service in names:
                with self.subTest(file=name, service=service):
                    self.assertIn(f'\n    logging: *{anchor}\n', '\n' + service_block(services, service) + '\n')

    def test_ci_and_attachment_callers_keep_source_builds(self):
        workflow = (ci.ROOT / '.github/workflows/ci.yml').read_text()
        self.assertIn('for mode in local prod dev; do', workflow)
        self.assertIn('docker compose --env-file .env.example config --quiet', workflow)
        files = 'infrastructure/docker-compose.yaml:infrastructure/docker-compose.local.yaml:infrastructure/ci/compose.test.yaml'
        self.assertIn('COMPOSE_FILE: ' + files, workflow)
        self.assertIn('-f infrastructure/docker-compose.local.yaml -f infrastructure/ci/compose.test.yaml', workflow)
        # prod 파일은 설정 렌더링(config --quiet)에만 쓰고 CI가 prod 이미지를 받거나 띄우지 않는다.
        for line in workflow.splitlines():
            if 'docker-compose.prod.yaml' in line:
                self.assertIn('config --quiet', line)
        self.assertIn('-f infrastructure/docker-compose.prod.yaml -f infrastructure/docker-compose.demo.yaml config --quiet', workflow)
        attachment = (ci.ROOT / 'infrastructure/tests/test_attachment_environment.py').read_text()
        self.assertIn('infrastructure/docker-compose.local.yaml', attachment)
        self.assertNotIn('infrastructure/docker-compose.prod.yaml', attachment)
        overlay = (ci.ROOT / 'infrastructure/ci/compose.test.yaml').read_text()
        for service in ('postgres', 'core-service', 'content-service'):
            block = re.split(r'\n  [a-z][\w-]*:\n', overlay.split('  ' + service + ':\n', 1)[1], maxsplit=1)[0]
            self.assertIn('ports: !reset []', block)

    def test_langfuse_is_one_file_that_dev_and_prod_include(self):
        langfuse = read(LANGFUSE_COMPOSE)
        services = re.findall(r'(?m)^  ([a-z][\w-]*):$', langfuse.split('\nservices:\n', 1)[1].split('\nvolumes:\n', 1)[0])
        # 2026-11-23 사용자 결정: PostgreSQL·MinIO는 앱 스택의 것을 쓰고 Langfuse 전용 컨테이너를 띄우지 않는다.
        # ClickHouse·Redis는 앱 스택에 같은 저장소가 없고 Langfuse 필수라 남긴다.
        self.assertEqual({'langfuse-web', 'langfuse-worker', 'langfuse-clickhouse', 'langfuse-redis'}, set(services))
        self.assertIn('DATABASE_URL: ${LANGFUSE_DATABASE_URL:-postgresql://${DATABASE_USER:?Set DATABASE_USER}:'
                      '${DATABASE_PASSWORD:?Set DATABASE_PASSWORD}@postgres:5432/langfuse}\n', langfuse)
        for kind in ('EVENT', 'MEDIA'):
            self.assertIn(f'LANGFUSE_S3_{kind}_UPLOAD_ENDPOINT: ${{LANGFUSE_S3_ENDPOINT:-http://minio:9000}}\n', langfuse)
            self.assertIn(f'LANGFUSE_S3_{kind}_UPLOAD_BUCKET: ${{ATTACHMENT_S3_BUCKET:-storyfork-setting-attachments}}\n', langfuse)
            self.assertIn(f'LANGFUSE_S3_{kind}_UPLOAD_ACCESS_KEY_ID: ${{AWS_ACCESS_KEY_ID', langfuse)
        self.assertNotIn('LANGFUSE_DB_PASSWORD', langfuse)
        self.assertNotIn('LANGFUSE_MINIO_PASSWORD', langfuse)
        dev, prod = read('infrastructure/docker-compose.dev.yaml'), read('infrastructure/docker-compose.prod.yaml')
        # 원격 CD는 --project-directory 때문에 상대 경로가 어긋나므로 dev만 임시로 둔 절대 경로를 받는다.
        self.assertIn('\ninclude:\n  - path: ${CD_LANGFUSE_COMPOSE_FILE:-docker-compose.langfuse.yaml}\n', dev)
        self.assertIn('\ninclude:\n  - path: docker-compose.langfuse.yaml\n', prod)
        for source in (dev, prod):
            self.assertNotIn('\n  langfuse-web:\n', source)  # 정의를 복제하지 않는다.
        # 로컬 기본 진입점(루트 compose.yaml)도 별도 include 항목으로 같은 프로젝트에 항상 켠다. base·local 파일은 Langfuse를 모른다.
        self.assertIn('\n  - path: ./infrastructure/docker-compose.langfuse.yaml\n', read('compose.yaml'))
        for path in ('infrastructure/docker-compose.yaml', 'infrastructure/docker-compose.local.yaml'):
            self.assertNotIn('langfuse.yaml', read(path), path)

    def test_langfuse_web_has_no_host_port_or_login_user(self):
        # 2026-11-23 사용자 결정: Langfuse 웹 화면을 쓰지 않는다. 컨테이너는 AI·운영이 부르는 API 서버라 남기되
        # 호스트 포트와 로그인용 초기 관리자를 두지 않고 가입도 막는다. 프로젝트·API 키만 헤드리스로 만든다.
        langfuse = read(LANGFUSE_COMPOSE)
        web = service_block(langfuse, 'langfuse-web')
        self.assertNotIn('ports:', web)
        self.assertNotIn('LANGFUSE_WEB_PORT', langfuse)
        self.assertEqual({'AUTH_DISABLE_SIGNUP'}, set(re.findall(r'(?m)^      (AUTH_\w+):', web)))
        self.assertIn('AUTH_DISABLE_SIGNUP: "true"\n', web)
        self.assertEqual({'LANGFUSE_INIT_ORG_ID', 'LANGFUSE_INIT_ORG_NAME', 'LANGFUSE_INIT_PROJECT_ID', 'LANGFUSE_INIT_PROJECT_NAME',
                          'LANGFUSE_INIT_PROJECT_PUBLIC_KEY', 'LANGFUSE_INIT_PROJECT_SECRET_KEY'},
                         set(re.findall(r'(?m)^      (LANGFUSE_\w+):', web)))
        # 공개 진입점(nginx·Vite)은 Langfuse 웹으로 가는 길을 두지 않는다.
        for path in ('frontend/nginx.conf', 'infrastructure/nginx.dev.conf', 'frontend/vite.config.ts'):
            self.assertNotIn('langfuse-web', read(path), path)

    def test_langfuse_keys_and_internal_addresses_reach_ai_and_operations(self):
        base = read('infrastructure/docker-compose.yaml')
        ai, operations = service_block(base, 'ai-service'), service_block(base, 'operations-service')
        for line in ('LANGFUSE_PUBLIC_KEY: ${LANGFUSE_PUBLIC_KEY:-}', 'LANGFUSE_SECRET_KEY: ${LANGFUSE_SECRET_KEY:-}'):
            self.assertIn(line, ai)
            self.assertIn(line, operations)
        # Langfuse 서버의 초기 프로젝트 키도 같은 변수에서 읽어 세 곳의 값이 항상 같다.
        langfuse = read(LANGFUSE_COMPOSE)
        self.assertIn('LANGFUSE_INIT_PROJECT_PUBLIC_KEY: ${LANGFUSE_PUBLIC_KEY:?', langfuse)
        self.assertIn('LANGFUSE_INIT_PROJECT_SECRET_KEY: ${LANGFUSE_SECRET_KEY:?', langfuse)
        # 컨테이너에서는 Langfuse를 내부 주소로 부른다(루트 .env의 localhost 값은 네이티브 실행용).
        self.assertIn('LANGFUSE_BASE_URL: http://langfuse-web:3000', ai)
        for line in ('OPERATIONS_LANGFUSE_BASE_URL: http://langfuse-web:3000',
                     'OPERATIONS_AI_BASE_URL: http://ai-service:8000', 'INTERNAL_TOKEN: ${INTERNAL_TOKEN:-}',
                     'OPERATIONS_RABBITMQ_HOST: ${CORE_RABBITMQ_HOST:-rabbitmq}', 'OPERATIONS_RABBITMQ_PORT: ${CORE_RABBITMQ_PORT:-5672}',
                     'OPERATIONS_RABBITMQ_USERNAME: ${CORE_RABBITMQ_USER:-storyfork}',
                     'OPERATIONS_RABBITMQ_PASSWORD: ${CORE_RABBITMQ_PASSWORD:-}'):
            self.assertIn(line, operations)

    def test_the_workers_that_call_the_prompt_optimizer_gateway_resolve_the_host_gateway_name(self):
        # 2026-11-24 #823: 자동 개선의 반성 모델은 호스트의 로컬 게이트웨이(PROMPT_OPTIMIZER_BASE_URL의 host.docker.internal)로 부른다.
        # Docker Desktop이 아닌 Linux에서는 이 이름이 자동으로 풀리지 않아, 반성을 부르는 ai-jobs-worker에도 ai-service처럼 host-gateway가 필요하다.
        base = read('infrastructure/docker-compose.yaml')
        for name in ('ai-service', 'ai-jobs-worker'):
            self.assertIn('extra_hosts:\n      - "host.docker.internal:host-gateway"', service_block(base, name), name)
        self.assertNotIn('host.docker.internal', service_block(base, 'ai-worker'))   # 반성을 부르지 않는 전처리 워커는 그대로다

    def test_operations_waits_for_the_broker_it_publishes_alerts_to(self):
        for name in ('local', 'dev'):
            with self.subTest(file=name):
                operations = service_block(read(f'infrastructure/docker-compose.{name}.yaml'), 'operations-service')
                self.assertIn('rabbitmq:\n        condition: service_healthy', operations)

    def test_configuration_job_supplies_every_required_dev_and_prod_value(self):
        # .env.example는 비밀값을 비워 두므로 dev·prod·Langfuse가 :? 로 요구하는 값은 job의 합성 값이 채워야 config가 통과한다.
        job = read('.github/workflows/ci.yml').split('\n  configuration:\n', 1)[1].split('\n    steps:\n', 1)[0]
        example = dict(line.split('=', 1) for line in read('.env.example').splitlines() if line and not line.startswith('#'))
        provided = set(re.findall(r'(?m)^ {6}([A-Z][A-Z0-9_]*):', job)) | {key for key, value in example.items() if value}
        for name in ('docker-compose.dev.yaml', 'docker-compose.prod.yaml', 'docker-compose.langfuse.yaml'):
            with self.subTest(file=name):
                required = set(re.findall(r'\$\{([A-Z][A-Z0-9_]*):\?', read('infrastructure/' + name)))
                self.assertEqual(set(), required - provided)

    def test_example_lists_the_native_operations_settings_blank(self):
        example = dict(line.split('=', 1) for line in read('.env.example').splitlines() if line and not line.startswith('#'))
        for key in ('OPERATIONS_LANGFUSE_BASE_URL', 'OPERATIONS_AI_BASE_URL', 'OPERATIONS_RABBITMQ_HOST', 'OPERATIONS_RABBITMQ_PORT',
                    'OPERATIONS_RABBITMQ_USERNAME', 'OPERATIONS_RABBITMQ_PASSWORD'):
            with self.subTest(key=key):
                self.assertEqual('', example[key])

    def test_example_does_not_activate_deployment_or_supply_signing_keys(self):
        source = (ci.ROOT / '.env.example').read_text()
        active = dict(line.split('=', 1) for line in source.splitlines() if line and not line.startswith('#'))
        self.assertFalse(any(key.startswith(('PROD_', 'CD_')) for key in active))
        for key in ('AUTH_JWT_SECRET', 'DATABASE_USER', 'DATABASE_PASSWORD', 'CONTENT_CORE_AUTH_TOKEN', 'INTERNAL_TOKEN'):
            self.assertEqual('', active[key])
        self.assertEqual('false', active['AUTH_COOKIE_SECURE'])
        self.assertEqual('5173', active['WEB_PORT'])
        self.assertNotIn('PROD_', source)
        self.assertNotIn('GETSTREAM_API_KEY', source)
        self.assertIn('CD_DIRECTORY', source)


class SystemContractTest(unittest.TestCase):
    def test_scalar_uses_the_explicit_service_database(self):
        from unittest.mock import Mock

        module = ast.parse(read('infrastructure/system/test_http.py'))
        function = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == 'scalar')
        compose = Mock(return_value='1')
        namespace = {'os': os, 'compose': compose}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<scalar-contract>', 'exec'), namespace)
        with patch.dict(os.environ, {'DATABASE_USER': 'ci-user'}, clear=True):
            for database in ('storyfork_core', 'storyfork_content'):
                self.assertEqual('1', namespace['scalar'](database, 'SELECT 1'))
                compose.assert_called_with('exec', '-T', 'postgres', 'psql', '--no-psqlrc', '-U', 'ci-user',
                                           '-d', database, '-v', 'ON_ERROR_STOP=1', '-At', '-c', 'SELECT 1')

    def test_compose_rejects_any_non_source_build_file_selection(self):
        from unittest.mock import Mock

        module = ast.parse((ci.ROOT / 'infrastructure/system/test_http.py').read_text())
        function = next(node for node in module.body if isinstance(node, ast.FunctionDef) and node.name == 'compose')
        files = 'infrastructure/docker-compose.yaml:infrastructure/docker-compose.local.yaml:infrastructure/ci/compose.test.yaml'
        namespace = {'os': os, 're': re, 'subprocess': Mock()}
        exec(compile(ast.Module(body=[function], type_ignores=[]), '<compose-contract>', 'exec'), namespace)
        for selection in (files, files.replace('.local.yaml', '.prod.yaml'), ''):
            with self.subTest(selection=selection), patch.dict(os.environ, {
                'GITHUB_ACTIONS': 'true', 'COMPOSE_PROJECT_NAME': 'storyfork-ci-1-1', 'COMPOSE_FILE': selection,
            }, clear=True):
                if selection == files:
                    namespace['compose']('version', '--short')
                    namespace['subprocess'].check_output.assert_called_once_with(
                        ['docker', 'compose', '--env-file', '.env.example', 'version', '--short'], text=True)
                    namespace['subprocess'].reset_mock()
                else:
                    with self.assertRaises(AssertionError):
                        namespace['compose']('version', '--short')
                    namespace['subprocess'].check_output.assert_not_called()

    def test_system_is_pytest_with_existing_http_client_and_ci_owned_lifecycle(self):
        source = (ci.ROOT / 'infrastructure/system/test_http.py').read_text()
        module = ast.parse(source)
        names = {node.name for node in module.body if isinstance(node, ast.FunctionDef)}
        self.assertTrue({'test_health', 'test_auth', 'test_content', 'test_ai_failure'} <= names)
        self.assertIn('import httpx2', source)
        self.assertIn('@pytest.fixture', source)
        self.assertIn('GITHUB_ACTIONS', source)
        self.assertIn('storyfork-ci-', source)
        self.assertNotIn('def main(', source)
        self.assertNotIn('class Client', source)
        self.assertFalse((ci.ROOT / 'infrastructure/ci/system_http.py').exists())
        workflow = (ci.ROOT / '.github/workflows/ci.yml').read_text()
        self.assertIn('up --build -d --wait', workflow)
        self.assertIn('curl --retry', workflow)
        self.assertIn('down --volumes --remove-orphans', workflow)

    def test_core_auth_timeout_fault_preserves_transport_and_strict_error_contract(self):
        from types import SimpleNamespace
        from unittest.mock import Mock, call

        module = ast.parse((ci.ROOT / 'infrastructure/system/test_http.py').read_text())
        function = next(node for node in module.body if isinstance(node, ast.FunctionDef)
                        and node.name.startswith('test_content_core_auth_'))
        # Execute only the scenario with test doubles: no pytest/httpx imports, HTTP or Docker.
        for status, code in [(504, 'CORE_AUTH_TIMEOUT'), (503, 'CORE_AUTH_UNAVAILABLE'),
                             (401, 'UNAUTHORIZED'), (200, ''), (504, 'CORE_AUTH_UNAVAILABLE')]:
            with self.subTest(status=status, code=code):
                compose = Mock()
                client = Mock()
                client.get.side_effect = [SimpleNamespace(status_code=200),
                    SimpleNamespace(status_code=status, json=lambda: {'code': code}),
                    SimpleNamespace(status_code=200), SimpleNamespace(status_code=200)]
                namespace = {'compose': compose, 'time': Mock(monotonic=lambda: 0)}
                exec(compile(ast.Module(body=[function], type_ignores=[]), '<system-scenario>', 'exec'), namespace)
                scenario = lambda: namespace[function.name]({'client': client, 'path': '/api/v1/works/owned'})
                if (status, code) == (504, 'CORE_AUTH_TIMEOUT'):
                    scenario()
                    self.assertEqual([call('/api/v1/works/owned'), call('/api/v1/works/owned'),
                                      call('/api/v1/health'), call('/api/v1/works/owned')], client.get.call_args_list)
                else:
                    with self.assertRaises(AssertionError):
                        scenario()
                self.assertEqual([call('pause', 'core-service'), call('unpause', 'core-service')], compose.call_args_list)

    def test_system_mutations_refresh_csrf_per_request(self):
        source = (ci.ROOT / 'infrastructure/system/test_http.py').read_text()
        mutations = 0
        for function in ast.parse(source).body:
            if not isinstance(function, ast.FunctionDef):
                continue
            for index, statement in enumerate(function.body):
                for call in ast.walk(statement):
                    if (isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute)
                            and call.func.attr in {'post', 'put'} and isinstance(call.func.value, ast.Name)
                            and call.func.value.id in {'client', 'web'}):
                        with self.subTest(function=function.name, line=call.lineno):
                            self.assertGreater(index, 0)
                            self.assertEqual(f'refresh_csrf({call.func.value.id})', ast.unparse(function.body[index - 1]))
                        mutations += 1
        self.assertEqual(30, mutations)  # Anonymous missing-CSRF rejection stays intentionally unrefreshed.


class ConfigurationTest(unittest.TestCase):
    def test_spring_context_http_and_db_tests_are_not_unit_tests(self):
        import fnmatch
        import re
        boundary = re.compile(r"SpringBootTest|WebMvcTest|ApplicationContextRunner|AnnotationConfigApplicationContext|SpringApplicationBuilder|MockMvc|\bHttpClient\b|\bHttpServer\b|MockRestServiceServer|DriverManagerDataSource|Flyway\.configure")
        for service in ("core-service", "content-service", "operations-service"):
            root = ci.ROOT / "backend" / service
            build = (root / "build.gradle").read_text()
            block = build.split("def integrationTestClasses = [", 1)[1].split("]", 1)[0]
            patterns = re.findall(r"'([^']+)'", block)
            for source in (root / "src/test").rglob("*Test.*"):
                if source.suffix not in {".kt", ".java"}:
                    continue
                # 설명의 'MockMvc 없이' 같은 문구는 실행 의존성이 아니다.
                code = re.sub(r"/\*.*?\*/|(?m:^\s*//[^\n]*)", "", source.read_text(), flags=re.DOTALL)
                if boundary.search(code):
                    with self.subTest(service=service, test=source.name):
                        self.assertTrue(any(fnmatch.fnmatch("classes/" + source.stem + ".class", p) for p in patterns))
            self.assertIn("exclude integrationTestClasses", build)
            self.assertIn("include integrationTestClasses", build)

    def test_graph_credentials_are_redacted_and_only_content_integration_owns_neo4j(self):
        with patch.dict(os.environ, {'NEO4J_PASSWORD': 'short-graph-secret', 'TEST_WORLDSTUDIO_DATABASE_PASSWORD': 'short-db-secret'}):
            self.assertEqual('[redacted] [redacted]', ci.redact('short-graph-secret short-db-secret'))
        workflow = (ci.ROOT / '.github/workflows/ci.yml').read_text()
        integration = workflow_jobs(workflow)['service']
        self.assertIn("matrix.service == 'content' && 'neo4j:5.26.0-community'", integration)
        self.assertIn('NEO4J_URI: bolt://127.0.0.1:7687', integration)
        self.assertIn('NEO4J_PASSWORD:', integration)
        self.assertIn('"$RUNNER_TEMP/neo4j.log"', integration)
        configuration = workflow_jobs(workflow)['configuration']
        self.assertIn('NEO4J_PASSWORD: synthetic-config-only', configuration)
        self.assertNotIn('--profile', configuration)

    def test_nginx_proxy_waits_beyond_the_75s_generation_deadline(self):
        # Content의 AI 생성 대기(75초)보다 길어야 nginx가 먼저 끊지 않는다. 첫 일치가 서버 수준 값이다.
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            with self.subTest(proxy=path):
                timeout = re.search(r'^\s*proxy_read_timeout\s+(\d+)s;', read(path), re.M)
                self.assertTrue(timeout and int(timeout.group(1)) > 75, 'proxy must wait beyond the 75s generation deadline')

    def test_web_nginx_limits_anonymous_auth_attempts_per_forwarded_client(self):
        # NV-14: 로그인·가입·확인 메일 재발송·비밀번호 찾기·재설정만 센다. web 컨테이너의 $remote_addr는 앞단(Docker 게이트웨이)이라
        # 모두 같은 값이므로 키는 앞단이 붙이는 X-Forwarded-For의 마지막 값이다(앞쪽 값은 클라이언트가 채울 수 있다).
        # 헤더가 없거나 쓸 수 없는 값이면 $remote_addr로 센다. 키를 비워 두면 헤더만 빼서 제한을 피한다.
        text = read('frontend/nginx.conf')
        head, server = text.split('server {', 1)
        self.assertRegex(head, r'limit_req_zone \$auth_limit_key zone=auth:\d+m rate=30r/m;')
        self.assertIn('limit_req zone=auth burst=10 nodelay;', server)
        self.assertIn('limit_req_status 429;', server)
        block = re.search(r'map "\$uri\|\$http_x_forwarded_for" \$auth_limit_key \{(.*?)\n\}', head, re.S)
        self.assertTrue(block, 'the auth limit key map must be defined before the server block')
        entries = re.findall(r'^\s*"~([^"]+)" (\S+);$', block[1], re.M)

        def key(source):
            # nginx map처럼 정규식을 적힌 순서로 보고 처음 맞는 줄의 값을 쓴다($1은 캡처). 맞는 줄이 없으면 default ""이다.
            for pattern, value in entries:
                found = re.search(pattern, source)
                if found:
                    return found[1] if value == '$1' else value
            return ''

        for name in ['login', 'signup', 'resend-verification', 'forgot-password', 'reset-password']:
            route = '/api/v1/auth/' + name
            with self.subTest(route=route):
                self.assertEqual('2.2.2.2', key(route + '|1.1.1.1, 2.2.2.2'))
                self.assertEqual('9.9.9.9', key(route + '|9.9.9.9'))
                self.assertEqual('1.1.1.1', key(route + '|6.6.6.6, 1.1.1.1 '))
                for unusable in ['', ' ', ',', '1.1.1.1,']:
                    self.assertEqual('$remote_addr', key(route + '|' + unusable), 'a request without a usable forwarded address is counted by its own address')
        for route in ['/api/v1/auth/refresh', '/api/v1/auth/csrf', '/api/v1/auth/verify-email', '/api/v1/auth/login/x', '/api/v1/works']:
            for forwarded in ['1.1.1.1', '']:
                with self.subTest(route=route, forwarded=forwarded):
                    self.assertEqual('', key(route + '|' + forwarded))

    def test_world_studio_graph_public_routes_stay_content_owned(self):
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = (ci.ROOT / path).read_text()
            for location in ['location = /api/v1/world-studios {', 'location ^~ /api/v1/world-studios/ {']:
                self.assertIn(location + '\n        proxy_pass http://content-service:8081;', text)
        text = (ci.ROOT / 'frontend/vite.config.ts').read_text()
        self.assertIn('world-studios', text)

    def test_world_studio_proxy_accepts_card_attachment_uploads(self):
        # 설정 카드 첨부(#735)는 파일당 10 MiB(multipart 11 MiB)까지다. 세계관 프록시의 본문 한도가 그보다 작으면 nginx가 먼저 413으로 끊는다.
        route = '/api/v1/world-studios/world-id/cards/card-id/attachments/attachment-id/content'
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = (ci.ROOT / path).read_text()
            with self.subTest(proxy=path):
                self.assertEqual('http://content-service:8081', nginx_upstream(text, route))
                body = re.search(r'location \^~ /api/v1/world-studios/ \{([^}]*)\}', text)[1]
                self.assertGreaterEqual(int(re.search(r'client_max_body_size (\d+)m;', body)[1]), 11)

    def test_public_world_studio_routes_go_to_content(self):
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = (ci.ROOT / path).read_text()
            for location in ['location = /api/v1/public/world-studios {', 'location ^~ /api/v1/public/world-studios/ {']:
                self.assertIn(location + '\n        proxy_pass http://content-service:8081;', text)
        vite = (ci.ROOT / 'frontend/vite.config.ts').read_text()
        pattern = re.search(r"'([^']*world-studios[^']*)':\s*\{", vite)[1].replace('\\\\', '\\')
        for path in ['/api/v1/world-studios', '/api/v1/world-studios/id', '/api/v1/public/world-studios',
                     '/api/v1/public/world-studios?genre=sf&page=0&size=24', '/api/v1/public/world-studios/id']:
            self.assertRegex(path, pattern)
        for path in ['/api/v1/world-studios-extra', '/api/v1/public/world-studios-extra', '/api/v1/public/auth', '/api/v1/auth/csrf']:
            self.assertNotRegex(path, pattern)

    def test_work_world_link_and_reader_wiki_routes_go_to_content(self):
        # DEC-46: 연결 PUT /api/v1/works/{id}/world-studio와 독자 설정 위키 GET /api/v1/public/works/{id}/world-cards는
        # 새 location 없이 기존 works 접두로 Content에 간다(더 긴 접두나 정규식 location이 가로채지 않는다).
        routes = ['/api/v1/works/work-id/world-studio', '/api/v1/works/work-id/inherited-world', '/api/v1/public/works/work-id/world-cards']
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = (ci.ROOT / path).read_text()
            self.assertNotRegex(text, r'location\s+~')
            locations = re.findall(r'location (\^~ |= |)(/\S*) \{([^}]*)\}', text)
            for route in routes:
                with self.subTest(proxy=path, route=route):
                    _, prefix, body = max((l for l in locations if l[0] != '= ' and route.startswith(l[1])), key=lambda l: len(l[1]))
                    self.assertIn(prefix, ['/api/v1/works/', '/api/v1/public/works/'])
                    self.assertIn('proxy_pass http://content-service:8081;', body)
        vite = (ci.ROOT / 'frontend/vite.config.ts').read_text()
        pattern = re.search(r"'([^']*works[^']*)':\s*\{", vite)[1].replace('\\\\', '\\')
        for route in routes + ['/api/v1/public/works/work-id/world-cards?upto=3']:
            self.assertRegex(route, pattern)

    def test_operations_support_public_routes_expose_only_the_support_prefix(self):
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = (ci.ROOT / path).read_text()
            for location in ['location = /api/v1/operations/support {', 'location ^~ /api/v1/operations/support/ {']:
                self.assertIn(location + '\n        proxy_pass http://operations-service:8082;', text)
            # 서비스 토큰 CRUD(inquiries·notices·events)는 공개 진입점에 열지 않는다.
            for private in ['/api/v1/operations/inquiries', '/api/v1/operations/notices', '/api/v1/operations/events']:
                self.assertNotIn(private, text)
        text = (ci.ROOT / 'frontend/vite.config.ts').read_text()
        self.assertIn('(?:reports|members|admins|support|works|comments|admin/notices|public/notices|admin/events|public/events|admin/activities|dashboard|llmops|alerts|jobs|genres|credits|world-studios|card-categories|feedback-reports)', text)

    def test_operations_works_public_routes_go_to_operations(self):
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = (ci.ROOT / path).read_text()
            for location in ['location = /api/v1/operations/works {', 'location ^~ /api/v1/operations/works/ {']:
                self.assertIn(location + '\n        proxy_pass http://operations-service:8082;', text)

    def test_operations_comments_public_routes_go_to_operations(self):
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = (ci.ROOT / path).read_text()
            for location in ['location = /api/v1/operations/comments {', 'location ^~ /api/v1/operations/comments/ {']:
                self.assertIn(location + '\n        proxy_pass http://operations-service:8082;', text)

    def test_operations_admin_activities_public_route_goes_to_operations(self):
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = (ci.ROOT / path).read_text()
            for location in ['location = /api/v1/operations/admin/activities {', 'location ^~ /api/v1/operations/admin/activities/ {']:
                self.assertIn(location + '\n        proxy_pass http://operations-service:8082;', text)

    def test_operations_dashboard_llmops_alerts_and_jobs_routes_go_to_operations(self):
        # DEC-55: 운영 대시보드·LLMOps·경고·작업 감시 API는 네 접두와 하위 경로를 Operations로 보낸다(일반 /api보다 구체적).
        routes = ['/api/v1/operations/dashboard', '/api/v1/operations/llmops/traces?from=2026-11-19',
                  '/api/v1/operations/llmops/prompts/p/production', '/api/v1/operations/alerts',
                  '/api/v1/operations/alerts/rules/ai_failure_rate', '/api/v1/operations/jobs/runs/id/retry',
                  '/api/v1/operations/jobs/schedules', '/api/v1/operations/llmops/datasets',
                  '/api/v1/operations/llmops/datasets/simulation.act/items?page=2&size=20']
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            for route in routes:
                with self.subTest(proxy=path, route=route):
                    self.assertEqual('http://operations-service:8082', nginx_upstream(read(path), route))
        pattern = re.search(r"'(\^/api/v1/operations/[^']*)':\s*\{", read('frontend/vite.config.ts'))[1].replace('\\\\', '\\')
        for route in routes:
            with self.subTest(vite=route):
                self.assertRegex(route, pattern)
        for route in ['/api/v1/operations/dashboards', '/api/v1/operations/jobs-extra',
                      '/api/v1/operations/inquiries', '/api/v1/operations/notices']:
            with self.subTest(vite=route):
                self.assertNotRegex(route, pattern)

    def test_llmops_proxy_accepts_evaluation_dataset_uploads(self):
        # 평가 데이터셋 업로드(#868)는 파일 2 MB(multipart 3 MB)까지다. LLMOps 프록시의 본문 한도가 그보다 작으면 nginx가 먼저 413(HTML)으로 끊는다.
        route = '/api/v1/operations/llmops/datasets/simulation.act/items'
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            text = read(path)
            with self.subTest(proxy=path):
                self.assertEqual('http://operations-service:8082', nginx_upstream(text, route))
                body = re.search(r'location \^~ /api/v1/operations/llmops/ \{([^}]*)\}', text)[1]
                self.assertGreaterEqual(int(re.search(r'client_max_body_size (\d+)m;', body)[1]), 3)

    def test_genre_routes_go_to_content_and_operations(self):
        # DEC-56: 공개 장르 목록은 Content, 운영 장르 관리(목록·추가와 {code} 수정·order 순서)는 Operations로 간다(일반 /api(Core)보다 구체적).
        content = ['/api/v1/public/genres', '/api/v1/public/genres?x=1']
        operations = ['/api/v1/operations/genres', '/api/v1/operations/genres/genre-31', '/api/v1/operations/genres/order']
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            for route in content:
                with self.subTest(proxy=path, route=route):
                    self.assertEqual('http://content-service:8081', nginx_upstream(read(path), route))
            for route in operations:
                with self.subTest(proxy=path, route=route):
                    self.assertEqual('http://operations-service:8082', nginx_upstream(read(path), route))
        vite = read('frontend/vite.config.ts')
        content_pattern = re.search(r"'(\^/api/v1/\(\?:[^']*world-studios[^']*)':\s*\{", vite)[1].replace('\\\\', '\\')
        operations_pattern = re.search(r"'(\^/api/v1/operations/[^']*)':\s*\{", vite)[1].replace('\\\\', '\\')
        for route in content:
            with self.subTest(vite=route):
                self.assertRegex(route, content_pattern)
        for route in operations:
            with self.subTest(vite=route):
                self.assertRegex(route, operations_pattern)
        for route in ['/api/v1/public/genres-extra', '/api/v1/public/genre']:
            with self.subTest(vite=route):
                self.assertNotRegex(route, content_pattern)
        for route in ['/api/v1/operations/genres-extra', '/api/v1/operations/genre']:
            with self.subTest(vite=route):
                self.assertNotRegex(route, operations_pattern)

    def test_card_category_and_world_studio_routes_go_to_content_and_operations(self):
        # 운영자 콘텐츠 관리: 공개 카드 카테고리 목록은 Content, 운영 카드 카테고리·세계관 제한·회차 제한·묶음 잔액은 Operations로 간다(일반 /api(Core)보다 구체적).
        content = ['/api/v1/public/card-categories', '/api/v1/public/card-categories?x=1']
        operations = ['/api/v1/operations/card-categories', '/api/v1/operations/card-categories/location', '/api/v1/operations/card-categories/order',
                      '/api/v1/operations/world-studios', '/api/v1/operations/world-studios/7c9e/restriction',
                      '/api/v1/operations/works/w1/episodes', '/api/v1/operations/works/w1/episodes/3/restriction',
                      '/api/v1/operations/credits/balances', '/api/v1/operations/reports/r1/restriction']
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            for route in content:
                with self.subTest(proxy=path, route=route):
                    self.assertEqual('http://content-service:8081', nginx_upstream(read(path), route))
            for route in operations:
                with self.subTest(proxy=path, route=route):
                    self.assertEqual('http://operations-service:8082', nginx_upstream(read(path), route))
        vite = read('frontend/vite.config.ts')
        content_pattern = re.search(r"'(\^/api/v1/\(\?:[^']*world-studios[^']*)':\s*\{", vite)[1].replace('\\\\', '\\')
        operations_pattern = re.search(r"'(\^/api/v1/operations/[^']*)':\s*\{", vite)[1].replace('\\\\', '\\')
        for route in content:
            with self.subTest(vite=route):
                self.assertRegex(route, content_pattern)
        for route in operations:
            with self.subTest(vite=route):
                self.assertRegex(route, operations_pattern)
        for route in ['/api/v1/public/card-categories-extra', '/api/v1/public/card-category']:
            with self.subTest(vite=route):
                self.assertNotRegex(route, content_pattern)
        for route in ['/api/v1/operations/card-categories-extra', '/api/v1/operations/world-studios-extra', '/api/v1/operations/card-category']:
            with self.subTest(vite=route):
                self.assertNotRegex(route, operations_pattern)

    def test_operations_credits_routes_go_to_operations(self):
        # DEC-57: 운영 크레딧(회원별 잔액·내역, 수동 지급·회수)은 접두와 하위 경로를 Operations로 보낸다(일반 /api(Core)보다 구체적).
        routes = ['/api/v1/operations/credits', '/api/v1/operations/credits/members/7c9e',
                  '/api/v1/operations/credits/members/7c9e/grants', '/api/v1/operations/credits/members/7c9e/revocations']
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            for route in routes:
                with self.subTest(proxy=path, route=route):
                    self.assertEqual('http://operations-service:8082', nginx_upstream(read(path), route))
        pattern = re.search(r"'(\^/api/v1/operations/[^']*)':\s*\{", read('frontend/vite.config.ts'))[1].replace('\\\\', '\\')
        for route in routes:
            with self.subTest(vite=route):
                self.assertRegex(route, pattern)
        for route in ['/api/v1/operations/credits-extra', '/api/v1/operations/credit']:
            with self.subTest(vite=route):
                self.assertNotRegex(route, pattern)

    def test_operations_feedback_reports_route_goes_to_operations(self):
        # #750: 운영자가 독자 제보를 읽는(읽기 전용) API는 접두와 하위 경로를 Operations로 보낸다(일반 /api(Core)보다 구체적).
        routes = ['/api/v1/operations/feedback-reports', '/api/v1/operations/feedback-reports?status=unchecked&page=1&size=20',
                  '/api/v1/operations/feedback-reports/r1']
        for path in ['frontend/nginx.conf', 'infrastructure/nginx.dev.conf']:
            for route in routes:
                with self.subTest(proxy=path, route=route):
                    self.assertEqual('http://operations-service:8082', nginx_upstream(read(path), route))
        pattern = re.search(r"'(\^/api/v1/operations/[^']*)':\s*\{", read('frontend/vite.config.ts'))[1].replace('\\\\', '\\')
        for route in routes:
            with self.subTest(vite=route):
                self.assertRegex(route, pattern)
        for route in ['/api/v1/operations/feedback-reports-extra', '/api/v1/operations/feedback-report']:
            with self.subTest(vite=route):
                self.assertNotRegex(route, pattern)

    def test_redaction_does_not_keep_tokens_or_addresses(self):
        text = ci.redact('Bearer abc.def.ghi test@example.invalid #token=opaque-token ' + 'a' * 64)
        for secret in ['abc.def.ghi', 'test@example.invalid', 'opaque-token', 'a' * 64]:
            self.assertNotIn(secret, text)

    def test_operations_credentials_are_removed_from_failure_reports(self):
        secrets = {"OPERATIONS_SERVICE_TOKEN": "short-test-token", "DATABASE_PASSWORD": "test-password"}
        with patch.dict(os.environ, secrets):
            self.assertEqual("[redacted] [redacted]", ci.redact("short-test-token test-password"))

    def test_cd_publish_and_deploy_checkout_same_exact_source_sha(self):
        source = (ci.ROOT / '.github/workflows/publish-images.yml').read_text()
        for job in ['publish', 'deploy']:
            with self.subTest(job=job):
                checkout = source.split(f'\n  {job}:\n', 1)[1].split('uses: actions/checkout@', 1)[1].split('\n      - ', 1)[0]
                self.assertIn('ref: ${{ github.event.workflow_run.head_sha || github.sha }}', checkout)
                self.assertIn('persist-credentials: false', checkout)

    def test_cd_deploy_gets_the_build_trees_publish_computed(self):
        source = (ci.ROOT / '.github/workflows/publish-images.yml').read_text()
        publish, deploy = source.split('\n  deploy:\n', 1)
        self.assertIn('trees: ${{ steps.images.outputs.trees }}', publish)
        self.assertIn('CD_TREES: ${{ needs.publish.outputs.trees }}', deploy)
        self.assertIn('CD_TREES "$CD_TREES"', deploy)

    def test_cd_ssh_directory_uses_step_runner_temp(self):
        source = (ci.ROOT / '.github/workflows/publish-images.yml').read_text()
        deploy = source.split('\n  deploy:\n', 1)[1]
        job_env = deploy.split('\n    env:\n', 1)[1].split('\n    steps:\n', 1)[0]
        self.assertNotIn('${{ runner.', job_env)
        prepare = deploy.split('      - name: Prepare SSH\n', 1)[1].split('\n      - name:', 1)[0]
        self.assertIn('SSH_DIR="$RUNNER_TEMP/storyfork-ssh"', prepare)
        self.assertIn('printf \'SSH_DIR=%s\\n\' "$SSH_DIR" >> "$GITHUB_ENV"', prepare)

    def test_mobile_cd_keeps_the_cd_guards_and_only_the_release_job_can_write(self):
        # iOS 시뮬레이터 CD(#943): 트리거·가드는 publish-images.yml과 같고, 서명 없는 빌드이며, 쓰기 권한은 release job만 가진다.
        source = read('.github/workflows/mobile-cd.yml')
        triggers = source.split('\non:\n', 1)[1].split('\npermissions:\n', 1)[0]
        self.assertIn('  workflow_run:\n    workflows: [CI]\n    branches: [develop]\n    types: [completed]\n  workflow_dispatch:\n', triggers)
        self.assertNotIn('pull_request', triggers)
        self.assertNotRegex(source, r'(?m)^name: CD$')  # publish-images.yml의 CD와 이름이 겹치지 않는다
        jobs = workflow_jobs(source)
        # 모바일은 main 전환 여부가 미정이라 develop의 성공한 같은 저장소 push/수동 CI만 받는다(publish의 develop 조건과 같은 항목).
        mobile = re.search(r'(?m)^    if: (.*)$', jobs['changes'])[1]
        for clause in ("github.event.workflow_run.conclusion == 'success'", "github.event.workflow_run.head_branch == 'develop'",
                       'github.event.workflow_run.head_repository.full_name == github.repository', "github.ref == 'refs/heads/develop'"):
            self.assertIn(clause, mobile)
        self.assertNotIn('main', mobile)
        self.assertEqual({'release'}, {name for name, body in jobs.items() if 'contents: write' in body})
        self.assertIn('\nconcurrency:\n  group: storyfork-mobile-ios-cd\n  cancel-in-progress: false\n', source)
        self.assertRegex(jobs['build'], r'(?m)^    runs-on: macos-\d+$')  # macos-latest가 아니라 고정해 Xcode가 몰래 바뀌지 않게 한다
        self.assertIn('CODE_SIGNING_ALLOWED=NO', jobs['build'])
        self.assertIn('\n    needs: build\n', jobs['release'])  # 빌드가 실패하면 릴리스를 갱신하지 않는다

    def test_mobile_cd_compares_with_the_last_released_build(self):
        # 뒤이은 push가 CI를 취소하거나 대기 중 run이 교체돼 건너뛴 mobile/ 변경도 다음 run이 싣도록, 첫 부모가 아니라 마지막 릴리스(태그)의 커밋과 비교한다.
        source = read('.github/workflows/mobile-cd.yml')
        self.assertIn('\nenv:\n  TAG: mobile-ios-latest\n', source)
        changes = workflow_jobs(source)['changes']
        self.assertIn('fetch-depth: 0', changes)  # 태그의 커밋이 얼마나 오래됐든 비교할 수 있게 전체 기록과 태그를 받는다
        self.assertIn('fetch-tags: true', changes)
        self.assertNotIn('fetch-depth: 2', changes)
        diff = re.search(r'(?s)- id: diff\n.*', changes)[0]
        self.assertIn('git rev-parse --verify --quiet "refs/tags/$TAG^{commit}"', diff)
        self.assertIn("printf '%s^1' \"$TARGET_SHA\"", diff)  # 태그가 없으면(첫 빌드) 대상 커밋의 첫 부모
        self.assertIn('git diff --name-only "$base" "$TARGET_SHA" -- mobile', diff)

    def test_mobile_cd_replaces_the_release_before_moving_the_tag(self):
        # 태그를 먼저 옮기면 edit·upload가 실패했을 때 태그만 새 커밋이고 zip은 옛 빌드라, 다음 실행이 태그 비교로 '변경 없음'이라 건너뛴다.
        # 그래서 릴리스가 이미 있으면 zip 교체 → 본문 갱신 → 태그 이동 순서이고, 릴리스가 없을 때만 --verify-tag가 태그를 먼저 요구한다.
        # release 단계 스크립트를 가짜 gh(셸 함수)로 실행해 호출 순서와 실패 시 태그 이동 여부를 본다.
        job = workflow_jobs(read('.github/workflows/mobile-cd.yml'))['release']
        script = re.sub(r'(?m)^ {10}', '', re.search(r'run: \|\n((?: {10}.*\n|\n)+)', job)[1])
        fake_gh = (
            'gh() {\n'
            '  echo "$*" >> commands\n'
            '  case "$*" in\n'
            '    "release view"*) [[ "$FAKE_RELEASE" == present ]] || return 1 ;;\n'
            '    "api repos/"*"/git/ref/tags/"*) [[ "$FAKE_TAG" == present ]] || return 1 ;;\n'
            '  esac\n'
            '  [[ -z "$FAKE_FAIL" || "$*" != *"$FAKE_FAIL"* ]] || return 1\n'
            '}\n'
        )

        def run(release, tag, fail=''):
            """(종료 코드, 확인용 조회를 뺀 gh 호출 줄들)"""
            with tempfile.TemporaryDirectory() as directory:
                env = dict(os.environ, TAG='mobile-ios-latest', TARGET_SHA='0123456789abcdef0123456789abcdef01234567', GITHUB_REPOSITORY='owner/repo',
                           MOBILE_API_BASE_URL='', FAKE_RELEASE=release, FAKE_TAG=tag, FAKE_FAIL=fail)
                result = subprocess.run([shutil.which('bash') or 'bash', '-se'], input=fake_gh + script, cwd=directory, env=env, capture_output=True, text=True)
                lines = Path(directory, 'commands').read_text().splitlines() if Path(directory, 'commands').exists() else []
            return result.returncode, [line for line in lines if not line.startswith('release view') and '/git/ref/tags/' not in line]

        def steps(lines):
            names = {'release upload': 'upload', 'release edit': 'edit', 'release create': 'create', 'api --method': 'tag'}
            return [next(name for prefix, name in names.items() if line.startswith(prefix)) for line in lines]

        code, lines = run('present', 'present')
        self.assertEqual((0, ['upload', 'edit', 'tag']), (code, steps(lines)))
        self.assertIn('--method PATCH', lines[-1])
        code, lines = run('present', 'present', fail='release upload')
        self.assertNotEqual(0, code)
        self.assertEqual(['upload'], steps(lines))  # zip 교체가 실패하면 본문도 태그도 건드리지 않는다
        code, lines = run('present', 'present', fail='release edit')
        self.assertNotEqual(0, code)
        self.assertEqual(['upload', 'edit'], steps(lines))  # 본문 갱신이 실패해도 태그는 옛 커밋에 남아 다음 실행이 다시 싣는다
        for tag, method in (('absent', '--method POST'), ('present', '--method PATCH')):
            with self.subTest(release='absent', tag=tag):
                code, lines = run('absent', tag)
                self.assertEqual((0, ['tag', 'create', 'upload']), (code, steps(lines)))
                self.assertIn(method, lines[0])
                self.assertIn('--verify-tag', lines[1])

    def test_cd_is_one_trusted_publish_then_deploy_workflow(self):
        source = (ci.ROOT / '.github/workflows/publish-images.yml').read_text()
        self.assertIn('name: CD', source)
        self.assertIn('needs: publish', source)
        self.assertIn('head_repository.full_name == github.repository', source)
        self.assertIn("github.ref == 'refs/heads/develop'", source)
        self.assertIn("github.event.workflow_run.event == 'push'", source)
        self.assertIn('environment: develop-cd', source)
        self.assertIn('StrictHostKeyChecking=yes', source)
        self.assertFalse((ci.ROOT / '.github/workflows/deploy-develop.yml').exists())


if __name__ == "__main__":
    unittest.main()
