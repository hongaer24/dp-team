"""Windows 上启动 ironm_agent.server。

psycopg 的异步模式在 Windows 上不能用默认的 ProactorEventLoop，要换成 Selector ——
mirobody 自己在 vendor/mirobody/mirobody/cli.py 末尾就这么做，ironm_agent.server 没有这一步，
所以这里补上再调它的 main()。用法和 python -m ironm_agent.server 一样。
"""

import asyncio
import sys

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

from ironm_agent.server import main  # noqa: E402

main()
