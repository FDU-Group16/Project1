"""Service-authenticated delivery to the D-01 directory, D-03 and D-04."""
import httpx

from .http_directory import text_field, valid_base_url
from .m1_client import SyncFailure


class DClient:
    def __init__(self, base_url, token, timeout=3, transport=None):
        self.base_url, self.token = base_url.rstrip("/"), token
        self.timeout, self.transport = timeout, transport

    def request(self, method, path, expected_status, **kwargs):
        if not valid_base_url(self.base_url) or not self.token or not all(33 <= ord(c) <= 126 for c in self.token):
            raise SyncFailure("D 服务地址或 D_M3_TOKEN 未配置", True)
        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=False, trust_env=False, transport=self.transport) as client:
                response = client.request(method, self.base_url + path,
                                          headers={"Authorization": f"Bearer {self.token}"}, **kwargs)
            if response.status_code not in expected_status:
                raise SyncFailure(f"D 接口返回 HTTP {response.status_code}",
                                  response.status_code >= 500 or response.status_code in {408, 429})
            content = response.json()
        except (httpx.RequestError, httpx.InvalidURL):
            raise SyncFailure("D 服务网络异常或请求超时", True) from None
        except (ValueError, UnicodeError):
            raise SyncFailure("D 接口返回无效 JSON", False) from None
        if not isinstance(content, dict):
            raise SyncFailure("D 接口返回格式无效", False)
        return content

    def dispatchers(self):
        content = self.request("GET", "/internal/v1/users", {200}, params={"permission": "repair:dispatch"})
        items = content.get("items")
        if not isinstance(items, list) or not all(
                isinstance(item, dict) and text_field(item.get("id"))
                and isinstance(item.get("permissions"), list) and "repair:dispatch" in item["permissions"]
                for item in items):
            raise SyncFailure("D 调度员目录返回无效", False)
        return {item["id"] for item in items}

    def deliver(self, kind, payload):
        path = "/internal/v1/notifications" if kind == "NOTIFICATION" else "/internal/v1/audit-events"
        receipt = self.request("POST", path, {200, 202}, json=payload)
        if receipt.get("eventId") != payload["eventId"] or receipt.get("status") != "accepted":
            raise SyncFailure("D 回执与发件箱事件不匹配", False)
        if kind == "NOTIFICATION" and not text_field(receipt.get("notificationId")):
            raise SyncFailure("D 通知回执缺少通知编号", False)
