"""보수적인 변경 범위 선택·결과 집계·로그 정제. 테스트는 CI가 표준 도구로 직접 실행한다."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[2]
SERVICES = ("web", "core", "ai", "content", "operations")
SCENARIOS = ["health", "auth", "content", "ai"]


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True).strip("\n")


def comparison_base(event, payload):
    if event == "workflow_dispatch":
        return None  # 수동 실행은 명시적으로 모든 범위를 검증한다.
    sha = payload.get("pull_request", {}).get("base", {}).get("sha") if event == "pull_request" else payload.get("before")
    if not sha or not re.fullmatch(r"[0-9a-f]{40}", sha) or sha == "0" * 40:
        return None
    try:
        if event == "pull_request":
            return git("merge-base", sha, "HEAD")
        git("cat-file", "-e", sha + "^{commit}")
        return sha
    except subprocess.CalledProcessError:
        return None  # 새 브랜치·force push 등 기준선 부재는 전체 검증으로 fail-safe.


def changed_paths(base):
    return git("diff", "--name-only", "--no-renames", "-z", base, "HEAD").split("\0")[:-1]


def select(paths, full=False):
    scopes = {service: set() for service in SERVICES}
    scenarios = set()
    infra = full
    mobile = full

    def core(*features):
        scopes["core"].update(features)

    for path in paths:
        samples = 'infrastructure/sample-data/genre-templates/'
        if path.startswith((samples + 'expanded-relations/', samples + 'review/')) or path in {
            samples + 'expanded_generate.py', samples + 'expanded_test.py', samples + 'expanded_report.md',
            samples + 'build_traditions.py', samples + 'test_traditions.py'
        }:
            infra = True
            continue
        # 모바일(Expo) 앱은 자기 job(타입 검사·Node 단위 테스트)만 선택한다. 서비스·시스템 job은 돌리지 않고 문서는 건너뛴다.
        if path.startswith("mobile/"):
            mobile |= not path.endswith(".md")
            continue
        # 에이전트 지침·훅·스킬은 런타임과 무관하다(훅 테스트는 .agent-hooks에서 로컬 실행).
        if path.endswith(".md") or path.startswith(("docs/", "graphify-out/", ".agent-hooks/", ".agents/", ".claude/", ".codex/")) \
                or path in {"LICENSE", ".gitignore", ".graphifyrc"}:
            continue
        if path.startswith("frontend/"):
            scopes["web"].add("all")
            if not (".test." in path or path.startswith("frontend/src/test")):
                scenarios.update(SCENARIOS)
            infra |= path.endswith(("nginx.conf", "Dockerfile", "Dockerfile.dev"))
        elif path.startswith("backend/core-service/"):
            feature = next((name for name in ("auth", "_health", "_health_ai_service") if f"/core/{name}/" in path or f"/db/migration/{name}/" in path), None)
            if "/config/" in path or path.endswith(("Config.kt", "Properties.kt")):
                feature = None  # Bean/security 설정은 보수적으로 모든 Core 기능을 선택한다.
            core(*{"auth": ("auth",), "_health": ("health",), "_health_ai_service": ("health",)}.get(feature, ("all",)))
            # 삭제된 이전 콘텐츠 경로도 새 소유 서비스의 회귀를 선택한다.
            if feature is None:
                scopes["content"].add("all")
            if "/src/test/" not in path:
                scopes["web"].add("all")
                scopes["content"].add("all")  # Core 인증/공개 계약의 실제 소비자.
                scenarios.add("health")
                if feature == "auth":
                    core("all")
                    scenarios.update(("auth", "content"))
                elif feature is None:
                    scenarios.update(SCENARIOS)
                if feature in {None, "_health_ai_service"}:
                    scopes["ai"].add("all")
            infra |= "Dockerfile" in path
        elif path.startswith("backend/content-service/"):
            scopes["content"].add("all")
            if "/src/test/" not in path:
                core("all")
                scopes["web"].add("all")
                scopes["ai"].add("all")
                scenarios.update(SCENARIOS)
            infra |= ("Dockerfile" in path or path == 'backend/content-service/src/main/resources/genre-templates.json'
                      or path.startswith('backend/content-service/src/main/resources/sample-worlds-expanded/'))
        elif path.startswith("backend/operations-service/"):
            scopes["operations"].add("all")
        elif path.startswith("backend/ai-service/"):
            scopes["ai"].add("all")
            if "/tests/" not in path:
                core("health")
                scopes["content"].add("all")
                scopes["web"].add("all")
                scenarios.update(("health", "ai"))
            infra |= "Dockerfile" in path
        else:
            # ponytail: 모르는 실행 경로/공유 설정은 전체 서비스; 정밀 분석기는 필요할 때만.
            full = True
            infra = True
    if full:
        for scope in scopes.values():
            scope.add("all")
        scenarios.update(SCENARIOS)
        mobile = True
    rows = [{"service": service, "scope": "all" if "all" in scope else ",".join(sorted(scope))}
            for service, scope in scopes.items() if scope]
    # 모든 선택 서비스가 실제 통합 테스트를 가진다(Operations는 독립 CRUD/auth).
    integration = list(rows)
    return {"unit": rows, "integration": integration, "system": [s for s in SCENARIOS if s in scenarios], "infra": infra, "mobile": mobile}


def check_results(results, expected):
    if expected - results.keys():
        raise SystemExit("Required CI: missing required job results")
    for job, result in results.items():
        if result not in {"success", "skipped"} or (job in expected and result != "success"):
            raise SystemExit(f"Required CI: {job} ended as {result}")


def redact(text):
    for key in ("AUTH_JWT_SECRET", "INTERNAL_TOKEN", "CONTENT_CORE_AUTH_TOKEN", "OPERATIONS_SERVICE_TOKEN",
                "DATABASE_PASSWORD",
                "TEST_OPERATIONS_DATABASE_PASSWORD", "TEST_WORLDSTUDIO_DATABASE_PASSWORD", "NEO4J_PASSWORD",
                "OPENAI_API_KEY"):
        value = os.environ.get(key, "")
        if value:
            text = text.replace(value, "[redacted]")
    text = re.sub(r"[\w.+-]+@[\w.-]+", "[email]", text)
    # Bearer/JWT/fragment・hex・base64 토큰과 synthetic 사용자 식별자도 보관하지 않는다.
    text = re.sub(r"(?i)(bearer\s+|#token=)[^\s<\"']+", r"\1[redacted]", text)
    return re.sub(r"[A-Za-z0-9_+/=-]{32,}(?:\.[A-Za-z0-9_+/=-]+)*", "[redacted]", text)


def main():
    parser = argparse.ArgumentParser()
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("plan")
    reports = sub.add_parser("reports")
    reports.add_argument("output")
    reports.add_argument("paths", nargs="+")
    sub.add_parser("required")
    args = parser.parse_args()
    if args.action == "plan":
        payload = json.loads(Path(os.environ["GITHUB_EVENT_PATH"]).read_text())
        base = comparison_base(os.environ["GITHUB_EVENT_NAME"], payload)
        plan = select(changed_paths(base) if base else [], full=base is None)
        print(json.dumps({"base": base, **plan}, indent=2))
        with open(os.environ["GITHUB_OUTPUT"], "a") as output:
            # 서비스 job 하나가 단위·통합을 모두 실행한다. select가 두 목록을 같게 만들므로 행렬은 하나만 내보낸다.
            output.write(f"service={json.dumps({'include': plan['unit']})}\nservice_needed={str(bool(plan['unit'])).lower()}\n")
            output.write(f"system={','.join(plan['system'])}\nsystem_needed={str(bool(plan['system'])).lower()}\ninfra={str(plan['infra']).lower()}\n")
            output.write(f"mobile={str(plan['mobile']).lower()}\n")
        check_base = base
        if check_base is None:
            # 테스트 선택은 전체로 확장해도 공백 검사는 직전 변경만 확인한다.
            parents = [line[7:] for line in git("cat-file", "-p", "HEAD").split("\n\n", 1)[0].splitlines() if line.startswith("parent ")]
            check_base = parents[0] if parents else git("hash-object", "-t", "tree", "/dev/null")
        subprocess.run(["git", "diff", "--check", check_base, "HEAD"], cwd=ROOT, check=True)
    elif args.action == "reports":
        out = Path(args.output)
        out.mkdir(parents=True, exist_ok=True)
        for index, source in enumerate(args.paths):
            source = Path(source)
            files = source.rglob("*") if source.is_dir() else [source]
            for file in files:
                if file.is_file() and file.suffix in {".xml", ".txt", ".log", ".json"}:
                    target = out / str(index) / (file.relative_to(source) if source.is_dir() else file.name)
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_text(redact(file.read_text(errors="replace")))
    elif args.action == "required":
        expected = {tier for tier in ("service", "system", "configuration", "mobile", "android-demo")
                    if os.environ.get(tier.upper().replace("-", "_") + "_NEEDED") == "true"}
        expected.add("changes")
        check_results({job: value["result"] for job, value in json.loads(os.environ["NEEDS"]).items()}, expected)


if __name__ == "__main__":
    main()
