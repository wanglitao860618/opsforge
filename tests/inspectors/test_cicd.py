"""CI/CD 适配器单测：Token 脱敏（A6）、URL 构造、注册表、mutating 集合。

不依赖真实 Jenkins/GitLab（架构 §2 测试约定）。
"""

from __future__ import annotations

from argparse import Namespace

import pytest

from opsforge.core.errors import ConfigError
from opsforge.inspectors.cicd import CICD_ADAPTERS, get_adapter, gitlab, jenkins
from opsforge.inspectors.cicd.base import BaseCICDAdapter


# ---------------------------------------------------------------- 注册表
class TestRegistry:
    def test_builtin_adapters(self):
        assert set(CICD_ADAPTERS.list()) >= {"jenkins", "gitlab"}
        assert get_adapter("jenkins").key == "jenkins"
        assert get_adapter("gitlab").key == "gitlab"

    def test_unknown_adapter(self):
        with pytest.raises(ConfigError):
            get_adapter("does-not-exist")


# ---------------------------------------------------------------- Jenkins
class TestJenkins:
    def test_auth_header_basic_and_redacted(self):
        adapter = jenkins.jenkins_adapter
        real, display = adapter.auth_header({"user": "admin", "token": "sekret"})
        assert "Basic" in real and "sekret" not in real  # base64 后不含明文
        assert display == "Authorization: Basic ***"

    def test_auth_header_empty_without_token(self):
        real, display = jenkins.jenkins_adapter.auth_header({"user": "admin", "token": ""})
        assert real == "" and display == ""

    def test_build_separates_real_and_display(self):
        cfg = {"url": "https://jenkins.example.com/", "user": "admin", "token": "sekret"}
        real, display = jenkins.jenkins_adapter.build(cfg, "/api/json?tree=jobs[name]")
        assert "curl -sS" in real
        assert "Authorization" in real
        assert "jenkins.example.com/api/json" in real
        assert "***" in display
        assert "sekret" not in display

    def test_build_post_method(self):
        cfg = {"url": "https://j.example.com", "token": "t"}
        real, _ = jenkins.jenkins_adapter.build(cfg, "/job/x/build", method="POST")
        assert "-X POST" in real

    def test_resolve_request_urls(self):
        assert jenkins.resolve_request("jobs", Namespace())[0].startswith("/api/json")
        assert jenkins.resolve_request("queue", Namespace())[0].startswith("/queue/api/json")
        path = jenkins.resolve_request("build", Namespace(job="my-job", params="A=1"))[0]
        assert "/job/my-job/buildWithParameters?A=1" == path
        assert "lastBuild" in jenkins.resolve_request("console", Namespace(job="j", build=None))[0]

    def test_resolve_request_requires_job(self):
        with pytest.raises(ConfigError):
            jenkins.resolve_request("status", Namespace(job=None))

    def test_mutating(self):
        assert jenkins.MUTATING_ACTIONS == frozenset({"build"})


# ---------------------------------------------------------------- GitLab
class TestGitlab:
    def test_auth_header_private_token(self):
        real, display = gitlab.gitlab_adapter.auth_header({"token": "glpat-secret"})
        assert real == "PRIVATE-TOKEN: glpat-secret"
        assert display == "PRIVATE-TOKEN: ***"

    def test_build_token_not_in_display(self):
        cfg = {"url": "https://gitlab.example.com", "token": "glpat-secret"}
        real, display = gitlab.gitlab_adapter.build(cfg, "/api/v4/projects")
        assert "PRIVATE-TOKEN" in real
        assert "glpat-secret" in real
        assert "glpat-secret" not in display
        assert "PRIVATE-TOKEN: ***" in display

    def test_project_slash_encoded(self):
        path = gitlab.resolve_request("pipelines", Namespace(project="group/repo", pipeline=None))[0]
        assert "group%2Frepo" in path
        assert "/api/v4/projects/group%2Frepo/pipelines" in path

    def test_trigger_post_with_ref(self):
        path, method, data = gitlab.resolve_request(
            "trigger", Namespace(project="g/r", ref="develop")
        )
        assert method == "POST"
        assert data == "ref=develop"
        assert path.endswith("/pipeline")

    def test_mutating(self):
        assert gitlab.MUTATING_ACTIONS == frozenset({"trigger", "retry", "cancel"})

    def test_retry_requires_pipeline(self):
        with pytest.raises(ConfigError):
            gitlab.resolve_request("retry", Namespace(project="g/r", pipeline=None))


# ---------------------------------------------------------------- 基类契约
class TestBaseAdapter:
    def test_protocol_runtime_check(self):
        from opsforge.inspectors.cicd.base import CICDAdapter

        assert isinstance(jenkins.jenkins_adapter, CICDAdapter)
        assert isinstance(gitlab.gitlab_adapter, CICDAdapter)

    def test_no_header_build_clean(self):
        class NoAuth(BaseCICDAdapter):
            key = "none"

        real, display = NoAuth().build({"url": "https://x.example.com"}, "/api")
        assert "curl" in real
        assert "-H" not in real
        assert real == display
