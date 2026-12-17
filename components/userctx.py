"""请求级用户上下文 — 控制台网关按登录用户隔离数据根。

控制台（console/server/gateway.py）转发到本服务的请求会注入
``X-Console-User: <username>``（客户端自带同名头会被网关剥离，不能伪造）。
本模块只负责「当前请求属于哪个用户」，数据根路径解析与初始化在
``components/library.py``。

为什么用 contextvar：
  FastAPI 的同步路由跑在线程池里，一个进程同时服务多个用户的请求。模块级
  全局变量（旧 ``library._current``）会在并发时串库。contextvar 每个请求
  一份，线程池里的同步函数也会继承请求上下文（anyio 复制 context）。

没有该头 = 旧的全局数据根行为（本机直连调试 / 未升级网关）。
"""
import contextvars
import os
import re

#: 网关注入的用户名请求头（小写，ASGI scope headers 按小写存）
HEADER = "x-console-user"

#: 用户根目录默认值；可用环境变量 CONSOLE_USER_DIR 覆盖（与控制台一致）
DEFAULT_USER_ROOT = r"F:\User"

#: 应用数据子目录名（控制台建好 <用户根>/<应用>/ 骨架，服务只往里写）
APP_DIRNAME = "mediavault"

#: 用户名白名单：字母数字开头，可含 _ . @ -，最长 64
#: 只用于拼路径，必须挡住分隔符 / .. / 空名（控制台用户名自身规则更宽松，但
#: 这里不信任请求头，一律先校验）
_USER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.@-]{0,63}$")

#: 当前用户上下文：None=全局旧行为，否则 {"user","user_root","data_dir"}
_ctx: contextvars.ContextVar[dict | None] = contextvars.ContextVar(
    "mediavault_user_ctx", default=None)


def validate(username: str) -> bool:
    """用户名是否可以安全地拼进路径。"""
    return bool(username) and bool(_USER_RE.match(username))


def user_root_env() -> str:
    """用户根目录（环境变量优先，默认 E:\\User）。"""
    return os.environ.get("CONSOLE_USER_DIR") or DEFAULT_USER_ROOT


def resolve(username: str) -> dict:
    """解析某个用户的目录信息（只算路径，不建目录）。"""
    root = os.path.normpath(os.path.join(user_root_env(), username))
    return {
        "user": username,
        "user_root": root,
        "data_dir": os.path.join(root, APP_DIRNAME),
    }


def set_current(ctx: dict):
    """在当前请求上下文中激活用户，返回 token（供 reset）。"""
    return _ctx.set(ctx)


def reset(token) -> None:
    """请求结束时恢复上一个上下文。"""
    try:
        _ctx.reset(token)
    except ValueError:
        # token 来自别的 context（理论上不会发生），退化为清空
        _ctx.set(None)


def current() -> dict | None:
    """当前请求的用户上下文；无用户头时返回 None。"""
    return _ctx.get()


def is_active() -> bool:
    return _ctx.get() is not None
