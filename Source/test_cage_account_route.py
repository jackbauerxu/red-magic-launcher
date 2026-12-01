import contextlib
import io
from pathlib import Path
import plistlib
import tempfile
import unittest
from unittest.mock import patch

import cage_account_route as route


def result(**fields):
    return {"status": "completed", "data": fields}


class BindingTests(unittest.TestCase):
    def setUp(self):
        self.writes = []
        self.node = ""
        self.legacy = False
        self.ack = True
        self.persist = True
        self.drift = False
        self.read_count = 0
        self.fail_read = None
        self.empty_accounts = False
        self.operations = [{"name": route.ROSTER}, {"name": route.NODES},
                           {"name": route.UPDATE, "input_schema": {"properties": {
                               key: {"type": "string"} for key in ("action", "id", "proxy_node_id")}}}]

    def fake(self, cli, op, body=None, timeout=15):
        if op == route.ROSTER:
            self.read_count += 1
            if self.read_count == self.fail_read:
                raise TimeoutError()
            if self.empty_accounts:
                return result(accounts=[])
            node = "other" if self.drift and self.read_count > 1 else self.node
            return result(accounts=[dict(number=2, id="A", email="sensitive@work.test", proxy_node_id=node,
                                         desktop_dedicated_network=self.legacy)])
        if op == route.NODES:
            return result(sources=[{"nodes": [{"id": "b", "name": "Forbidden", "blocked_reason": "blocked"},
                                              {"id": "n1", "name": "Node One", "server": "1.2.3.4"}]}])
        self.assertEqual(op, route.UPDATE)
        self.writes.append(body)
        if self.persist:
            self.node = body["proxy_node_id"]
            self.legacy = False
        if not self.ack:
            raise TimeoutError()
        return result(accounts=[])

    def menu(self, *answers):
        out = io.StringIO()
        with patch.object(route, "locate_cli", return_value="/Cage"), patch.object(
                route, "run_json", return_value=result(operations=self.operations)), patch.object(
                route, "call", side_effect=self.fake), patch("builtins.input", side_effect=answers), contextlib.redirect_stdout(out):
            route.route_menu()
        text = out.getvalue()
        for secret in ("sensitive@work.test", "1.2.3.4", "Forbidden"):
            self.assertNotIn(secret, text)
        return text

    def test_write_verified(self):
        output = self.menu("1", "2", "YES")
        self.assertIn("已保存并读回", output)
        self.assertIn(route.EXIT_UNVERIFIED, output)
        self.assertEqual(self.writes, [{"action": "update", "id": "A", "proxy_node_id": "n1"}])
        self.assertEqual(self.read_count, 3)

    def test_cancel_and_noop(self):
        self.assertIn("已取消", self.menu("1", "2", "n"))
        self.assertIn("当前已使用", self.menu("1", "1"))
        self.assertEqual(self.writes, [])

    def test_incompatible_capability_or_roster_drift(self):
        self.drift = True
        self.assertIn("已经变化", self.menu("1", "2", "YES"))
        self.operations[-1]["input_schema"]["properties"].pop("proxy_node_id")
        self.assertIn("能力清单未声明", self.menu())
        self.assertEqual(self.writes, [])

    def test_legacy_can_revert(self):
        self.legacy = True
        self.assertIn("已保存并读回", self.menu("1", "1", "YES"))
        self.assertEqual(self.writes[0]["proxy_node_id"], "")

    def test_stale_readback_never_passes(self):
        self.persist = False
        self.assertIn("未能确认保存", self.menu("1", "2", "YES"))
        self.assertEqual(len(self.writes), 1)

    def test_lost_reply_checked_without_retry(self):
        self.ack = False
        self.assertIn("未收到成功响应", self.menu("1", "2", "YES"))
        self.assertEqual(len(self.writes), 1)

    def test_cli_absent_uses_native_instructions(self):
        with patch.object(route, "locate_cli", return_value=None), patch.object(route, "call") as call, contextlib.redirect_stdout(io.StringIO()) as out:
            route.route_menu()
            call.assert_not_called()
        self.assertIn("未找到 Cage CLI", out.getvalue())
        self.assertNotIn("展开", out.getvalue())


    def test_tag_018_rejects_absent_binding_field_even_with_named_operation(self):
        self.operations[-1]["input_schema"]["properties"].pop("proxy_node_id")
        observed = dict(result(operations=self.operations), version="0.1.8")
        with patch.object(route, "locate_cli", return_value="/cli"), patch.object(
                route, "run_json", return_value=observed), patch.object(route, "call") as call, contextlib.redirect_stdout(io.StringIO()) as out:
            route.route_menu()
            self.assertIn("Cage 0.1.8 支持环境级出口", out.getvalue())
            self.assertNotIn("展开", out.getvalue())
            call.assert_not_called()

    def test_inspect_support_reads_only_capabilities(self):
        observed = dict(result(operations=self.operations), version="0.2.3")
        with patch.object(route, "run_json", return_value=observed) as inspect, patch.object(route, "call") as call:
            status = route.inspect_binding("/cli")
            self.assertIn("Cage 0.2.3 已声明", status)
            self.assertIn("实际公网出口待验证", status)
            inspect.assert_called_once_with("/cli", ["capabilities"])
            call.assert_not_called()

    def test_installed_version_still_visible_when_offline_query_fails(self):
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp) / "Cage.app"
            cli = app / "Contents/Resources/cage"
            cli.parent.mkdir(parents=True)
            with (app / "Contents/Info.plist").open("wb") as stream:
                plistlib.dump({"CFBundleShortVersionString": "0.1.8"}, stream)
            with patch.object(route, "run_json", side_effect=TimeoutError()), patch.object(route, "call") as call:
                status = route.inspect_binding(cli)
                self.assertIn("Cage 0.1.8 能力查询失败", status)
                self.assertNotIn("缺少", status)
                call.assert_not_called()

    def test_bad_optional_bundle_metadata_does_not_mask_live_schema(self):
        with tempfile.TemporaryDirectory() as temp:
            app = Path(temp) / "Cage.app"
            cli = app / "Contents/Resources/cage"
            cli.parent.mkdir(parents=True)
            with (app / "Contents/Info.plist").open("wb") as stream:
                plistlib.dump([], stream)
            with patch.object(route, "run_json", return_value=dict(result(operations=self.operations), version="0.2.3")):
                self.assertIn("Cage 0.2.3 已声明", route.inspect_binding(cli))

    def test_invalid_schema_reported_unknown(self):
        with patch.object(route, "run_json", return_value=result(operations="irrelevant")):
            self.assertIn("能力查询失败", route.inspect_binding("/cli"))

    def test_missing_cli_does_no_probing(self):
        with patch.object(route, "run_json") as probe:
            self.assertIn("未检测", route.inspect_binding(None))
            probe.assert_not_called()

    def test_postwrite_read_failure_not_reported_as_unsupported(self):
        self.fail_read = 3
        out = self.menu("1", "2", "YES")
        self.assertIn("保存状态未知", out)
        self.assertNotIn("已保存并读回", out)
        self.assertEqual(len(self.writes), 1)

    def test_panel_query_failure_is_distinct_from_missing_capability(self):
        self.fail_read = 1
        self.assertIn("查询 Cage 账号或节点设置失败", self.menu())
        self.assertEqual(self.writes, [])

    def test_empty_roster(self):
        self.empty_accounts = True
        self.assertIn("请先在工作台添加账号", self.menu())
        self.assertEqual(self.writes, [])
