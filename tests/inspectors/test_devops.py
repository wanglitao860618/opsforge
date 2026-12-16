"""devops inspectors 单测：命令构造、门控表、编排 schema、报告分节。

全部为纯函数/纯数据测试，不依赖 SSH 或真实主机（架构 §2 测试约定）。
"""

from __future__ import annotations

import json
from argparse import Namespace

import pytest

from opsforge.core.errors import ConfigError
from opsforge.inspectors.devops import (
    cron,
    deploy,
    docker,
    kubernetes,
    nginx,
    playbook,
    report,
)


def args(**kwargs):
    """构造测试用 Namespace，填充公共默认值。"""
    base = dict(
        name=None,
        lines=100,
        grep=None,
        volumes=False,
        file=None,
        compose_action="up",
        resource="pods",
        namespace=None,
        container=None,
        replicas=2,
        path=None,
        cert_path=None,
        entry=None,
        pattern=None,
        image=None,
        rollout_timeout=120,
    )
    base.update(kwargs)
    return Namespace(**base)


# ---------------------------------------------------------------- Docker
class TestDocker:
    def test_ps_and_images(self):
        real, display = docker.build("ps", args())
        assert real.startswith("docker ps --format")
        assert real == display
        assert docker.build("images", args())[0].startswith("docker images")

    @pytest.mark.parametrize("action", ["restart", "stop", "prune", "compose"])
    def test_mutating_actions_gated(self, action):
        assert action in docker.MUTATING_ACTIONS

    def test_logs_requires_name(self):
        with pytest.raises(ConfigError):
            docker.build("logs", args(name=None))

    def test_logs_quotes_name_and_grep(self):
        cmd, _ = docker.build("logs", args(name="web 01", grep="error"))
        assert "docker logs --tail 100" in cmd
        assert "'web 01'" in cmd  # shlex.quote 加单引号
        assert "grep -i -- error" in cmd

    def test_prune_volumes(self):
        assert "--volumes" in docker.build("prune", args(volumes=True))[0]
        assert "--volumes" not in docker.build("prune", args(volumes=False))[0]

    def test_bad_compose_action(self):
        with pytest.raises(ConfigError):
            docker.build("compose", args(compose_action="rm -rf"))


# ---------------------------------------------------------------- K8s
class TestK8s:
    @pytest.mark.parametrize("action", ["restart", "scale", "undo", "apply"])
    def test_mutating_actions_gated(self, action):
        assert action in kubernetes.MUTATING_ACTIONS

    def test_namespace_applied(self):
        cmd, _ = kubernetes.build("get", args(namespace="prod"))
        assert "-n prod" in cmd
        assert cmd.startswith("kubectl get pods")

    def test_scale_replicas(self):
        cmd, _ = kubernetes.build("scale", args(name="api", replicas=5, namespace="prod"))
        assert "--replicas=5" in cmd
        assert "deployment/api" not in cmd  # 默认 resource 是 pods
        assert "pods/api" in cmd

    def test_bad_resource_rejected(self):
        with pytest.raises(ConfigError):
            kubernetes.build("get", args(resource="pods; rm -rf /"))

    def test_apply_requires_file(self):
        with pytest.raises(ConfigError):
            kubernetes.build("apply", args(name="x", file=None))


# ---------------------------------------------------------------- Nginx & Cron
class TestNginxCron:
    def test_nginx_reload_is_mutating(self):
        assert "reload" in nginx.MUTATING_ACTIONS
        assert "test" not in nginx.MUTATING_ACTIONS
        assert nginx.build("test", args())[0] == "nginx -t 2>&1"

    @pytest.mark.parametrize("action", ["add", "remove"])
    def test_cron_mutating(self, action):
        assert action in cron.MUTATING_ACTIONS

    def test_cron_add_escapes_quotes(self):
        cmd, _ = cron.build("add", args(entry="0 * * * * echo 'hi'"))
        assert "crontab -" in cmd
        assert "'\\''hi'\\''" in cmd  # 单引号被转义

    def test_cron_remove_requires_pattern(self):
        with pytest.raises(ConfigError):
            cron.build("remove", args(pattern=None))


# ---------------------------------------------------------------- Deploy
class TestDeploy:
    def test_all_kinds_mutating(self):
        assert deploy.MUTATING_ACTIONS == frozenset({"k8s", "docker"})

    def test_k8s_update_and_rollback(self):
        a = args(name="api", image="repo/api:v2", container="api", namespace="prod")
        upd, _ = deploy.build_k8s_update(a)
        assert "kubectl set image deployment/api api=repo/api:v2" in upd
        assert "rollout status" in upd
        rb, _ = deploy.build_k8s_rollback(a, "repo/api:v1")
        assert "repo/api:v1" in rb
        assert "rollout undo" in rb

    def test_k8s_update_requires_all(self):
        with pytest.raises(ConfigError):
            deploy.build_k8s_update(args(name="api", image=None, container="api"))

    def test_docker_deploy(self):
        cmd, _ = deploy.build_docker_deploy(args(file="docker-compose.yml"))
        assert "docker compose -f docker-compose.yml pull" in cmd
        assert "up -d --remove-orphans" in cmd


# ---------------------------------------------------------------- Playbook
class TestPlaybook:
    MINIMAL = {
        "name": "demo",
        "steps": [
            {"id": "s1", "command": "echo ok", "require_force": False}
        ],
    }

    def test_parse_minimal(self):
        plan = playbook.parse_plan(json.dumps(self.MINIMAL))
        assert plan["name"] == "demo"
        assert plan["steps"][0]["id"] == "s1"
        assert plan["continue_on_error"] is False

    def test_dangerous_step_forces_force(self):
        data = {
            "name": "danger",
            "steps": [
                {"id": "s1", "command": "systemctl stop nginx", "require_force": False}
            ],
        }
        plan = playbook.parse_plan(json.dumps(data))
        assert plan["steps"][0]["require_force"] is True

    def test_step_needs_force(self):
        step = {"require_force": True}
        assert playbook.step_needs_force(step, force=False) is True
        assert playbook.step_needs_force(step, force=True) is False

    def test_missing_fields_rejected(self):
        with pytest.raises(ConfigError):
            playbook.parse_plan(json.dumps({"steps": []}))
        with pytest.raises(ConfigError):
            playbook.parse_plan(json.dumps({"name": "x", "steps": [{"id": "s1"}]}))

    def test_display_command_redacts(self):
        shown = playbook.display_command("export GITLAB_TOKEN=abc123 && echo hi")
        assert "***" in shown
        assert "abc123" not in shown


# ---------------------------------------------------------------- Report
class TestReport:
    def test_parse_sections(self):
        stdout = (
            "===HOST===\nweb01\n===MEM===\nMem: 16384 12288 1024\n===DOCKER===\napi Exited\n"
        )
        sections = report.parse_sections(stdout)
        assert sections["host"] == "web01"
        assert "12288" in sections["mem"]
        assert "Exited" in sections["docker"]

    def test_report_script_uses_free_m(self):
        # A3 裁决：内存用 free -m（纯数字 MB）
        assert "free -m" in report.REPORT_SCRIPT
