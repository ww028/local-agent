"""Browser jobs are ephemeral; only paired extension origin and token hash persist."""

import hashlib
import re
import secrets
import time
from urllib.parse import parse_qsl, urlsplit, urlunsplit

from pydantic import BaseModel, ConfigDict, Field, field_validator

EXTENSION_ORIGIN = re.compile(r"^chrome-extension://[a-p]{32}$")
SENSITIVE = re.compile(
    r"token|secret|password|authorization|cookie|session|credential|api.?key|ticket|code|signature",
    re.I,
)


def target_url(value):
    if len(value) > 2048 or re.search(r"[\x00-\x20\\]", value):
        raise ValueError("网址包含不支持的字符")
    u = urlsplit(value)
    if u.scheme not in {"http", "https"} or not u.hostname or u.username or u.password:
        raise ValueError("仅支持不含账号密码的 HTTP/HTTPS 网址")
    try:
        u.port
    except ValueError as exc:
        raise ValueError("网址端口无效") from exc
    if any(
        SENSITIVE.search(k) for k, _ in parse_qsl(u.query, keep_blank_values=True)
    ) or SENSITIVE.search(u.fragment):
        raise ValueError("请移除认证信息、敏感查询参数或片段后再读取")
    if re.search(r"/(logout|signout|delete|remove|purchase|pay)(/|$)", u.path, re.I):
        raise ValueError("首版不打开退出、删除或支付动作地址")
    return value


def source_url(value):
    u = urlsplit(value)
    return urlunsplit((u.scheme, u.netloc, u.path or "/", "", ""))


def origin_of(value):
    u = urlsplit(value)
    port = u.port or (443 if u.scheme == "https" else 80)
    return u.scheme, (u.hostname or "").lower(), port


def redact(value):
    value = re.sub(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}", "[邮箱已掩码]", value)
    value = re.sub(
        r"(?i)(bearer\s+|(?:token|password|secret|cookie|authorization)\s*[:=]\s*)\S+",
        r"\1[已掩码]",
        value,
    )
    return re.sub(r"\beyJ[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\b", "[令牌已掩码]", value)


class Element(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(max_length=30)
    name: str = Field(max_length=200)
    href: str | None = Field(default=None, max_length=2048)


class Snapshot(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=300)
    url: str = Field(max_length=2048)
    text: str = Field(max_length=20000)
    elements: list[Element] = Field(default_factory=list, max_length=100)
    truncated: bool = False
    limitations: list[str] = Field(default_factory=list, max_length=10)

    @field_validator("limitations")
    @classmethod
    def bounded_limitations(cls, values):
        if any(len(v) > 300 for v in values):
            raise ValueError("限制说明过长")
        return values

    captured_at: str = Field(max_length=50)


class BrowserBridge:
    def __init__(self, clock=time.monotonic, store=None):
        self.clock = clock
        self.store = store
        self.code = None
        self.code_until = 0
        self.attempts = 0
        self.token_hash = None
        self.origin = None
        self.seen = None
        self.jobs = {}
        self.sockets = set()
        saved = store.load() if store else None
        if saved:
            self.origin, self.token_hash = saved["origin"], saved["token_hash"]

    def reset(self):
        self.code = None
        self.code_until = 0
        self.attempts = 0
        self.token_hash = None
        self.origin = None
        self.seen = None
        self.jobs = {}
        if self.store:
            self.store.clear()

    def pairing(self):
        self.reset()
        self.code = secrets.token_hex(4).upper()
        self.code_until = self.clock() + 300
        return {"code": self.code, "expires_in": 300}

    def pair(self, origin, code):
        if not EXTENSION_ORIGIN.fullmatch(origin or ""):
            raise PermissionError("请从安装的扩展控制页配对")
        self.attempts += 1
        if (
            self.attempts > 5
            or not self.code
            or self.clock() >= self.code_until
            or not secrets.compare_digest(self.code.encode("utf-8"), code.encode("utf-8"))
        ):
            raise PermissionError("配对码无效或过期，请重新生成")
        self.code = None
        token = secrets.token_urlsafe(32)
        self.token_hash = hashlib.sha256(token.encode()).hexdigest()
        self.origin = origin
        self.seen = self.clock()
        if self.store:
            self.store.save(origin, token)
        return {"token": token, "persistent": True}

    def authorize(self, origin, authorization):
        token = (authorization or "").removeprefix("Bearer ")
        if (
            not (authorization or "").startswith("Bearer ")
            or not self.token_hash
            or origin != self.origin
            or not secrets.compare_digest(
                hashlib.sha256(token.encode()).hexdigest(), self.token_hash
            )
        ):
            raise PermissionError("扩展连接已失效，请重新配对")
        self.seen = self.clock()

    def prune(self):
        for key, job in list(self.jobs.items()):
            if self.clock() >= job["retain_until"]:
                del self.jobs[key]
            elif self.clock() >= job["expires"] and job["status"] in {
                "queued",
                "dispatched",
                "awaiting_permission",
                "awaiting_user",
            }:
                job.update(status="expired", error="读取任务超时，请重新发起", snapshot=None)

    def status(self):
        self.prune()
        paired = bool(self.token_hash)
        return {
            "paired": paired,
            "connected": paired and self.seen is not None and self.clock() - self.seen < 45,
            "jobs": len(self.jobs),
        }

    def public(self, job):
        return {k: job[k] for k in ("id", "status", "source", "error", "snapshot", "analysis")}

    def create(self, url):
        self.prune()
        if not self.status()["paired"]:
            raise ValueError("请先在扩展完成一次配对")
        if len(self.jobs) >= 20:
            raise ValueError("读取任务已达上限，请清空连接或等待内容失效")
        url = target_url(url)
        key = secrets.token_hex(12)
        self.jobs[key] = dict(
            id=key,
            url=url,
            source=source_url(url),
            status="queued",
            error=None,
            snapshot=None,
            analysis=None,
            expires=self.clock() + 120,
            retain_until=self.clock() + 600,
        )
        return self.public(self.jobs[key])

    def get(self, key):
        self.prune()
        if key not in self.jobs:
            raise KeyError(key)
        return self.jobs[key]

    def next(self):
        self.prune()
        job = next((j for j in self.jobs.values() if j["status"] == "queued"), None)
        waiting = [
            dict(id=j["id"], url=j["url"], status=j["status"])
            for j in self.jobs.values()
            if j["status"] in {"awaiting_permission", "awaiting_user"}
        ]
        return {"job": {"id": job["id"], "url": job["url"]} if job else None, "waiting": waiting}

    def wait_permission(self, key):
        job = self.get(key)
        if job["status"] not in {"queued", "awaiting_permission"}:
            raise ValueError("任务已执行或失效")
        job.update(
            status="awaiting_permission",
            error="首次访问此站点：点击浏览器扩展图标授权后继续",
            expires=job["retain_until"],
        )

    def claim(self, key):
        job = self.get(key)
        if job["status"] not in {"queued", "awaiting_permission"}:
            raise ValueError("任务已领取或失效，不能重复打开")
        job["status"] = "dispatched"

    def result(self, key, status, snapshot, error):
        job = self.get(key)
        if job["status"] not in {"dispatched", "awaiting_user"}:
            raise ValueError("任务不是等待读取状态")
        if status == "completed":
            if not snapshot or not snapshot.text.strip():
                raise ValueError("正文为空，不能标为读取成功")
            if origin_of(snapshot.url) != origin_of(job["url"]):
                raise ValueError("跨来源跳转未授权，请对新来源另建读取任务")
            snapshot.url = source_url(target_url(source_url(snapshot.url)))
            snapshot.text = redact(snapshot.text)
            snapshot.title = redact(snapshot.title)
            for e in snapshot.elements:
                e.name = redact(e.name)
                if e.href:
                    try:
                        e.href = source_url(target_url(source_url(e.href)))
                    except ValueError:
                        e.href = None
            job["snapshot"] = snapshot.model_dump()
            job["analysis"] = None
        else:
            job["snapshot"] = None
        job["status"] = status
        job["error"] = {
            "awaiting_user": "请在目标标签页完成登录/验证，或检查跳转；同来源可在扩展重读，跨来源需新建任务",
            "failed": "无法读取该页面，请检查网址、站点权限和扩展提示",
        }.get(status)
        if status == "awaiting_user":
            job["expires"] = min(job["retain_until"], self.clock() + 600)
        # The browser-provided error is intentionally not logged or stored.
        return self.public(job)
