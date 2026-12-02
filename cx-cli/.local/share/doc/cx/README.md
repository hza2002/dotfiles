# cx 使用说明

`cx` 通过 CC Switch 查询 Codex 额度和切换账号。查询和切换前请关闭 CC Switch 图形界面。

| 命令 | 用途 |
| --- | --- |
| `cx` | 逐个实时查询 pro、plus、apple，以星号标出当前账号 |
| `cx plus` | 只查 plus 的实时额度、重置时间和可用重置额度；也可指定 pro 或 apple |
| `cx current` | 查看当前账号，不发起额度查询 |
| `cx use plus` | 切换到 plus 并重启 Codex app-server。若已有未完成的重启，可运行同一命令重试 |

目标账号已经生效且没有待处理的重启时，`cx use` 会直接返回。切换或重新登录
中途退出时，`cx` 会保留待重启标记，直到 app-server 重启成功。

## 为什么逐个查询

CC Switch 5.11.4 查询一个账号的额度时，可能刷新凭证并把整份账号表写回磁盘。多个进程同时查询不同账号，也可能覆盖彼此的更新。因此，`cx` 每次只发起一个查询，多个终端的 `cx` 操作也会排队。直接运行的 `cc-switch` 命令不受这把锁约束。凭证由 CC Switch 管理；`cx` 每次现查额度，没有独立的凭证或额度缓存。

## 查询缓慢或登录失效

查看最近一次操作可先运行：

```sh
tail -n 40 ~/.local/state/cx/events-"$(date -u +%F)".jsonl
```

日志按 UTC 日期分文件。跨午夜排查时也查看前一天的文件；同一天发生轮转时，较早记录在 `events-YYYY-MM-DD.previous.jsonl`。结合时间和 `pid` 对照同一次调用的事件。

| 日志字段或结果 | 如何判断 |
| --- | --- |
| `command.wait_ms`、`quota.duration_ms` | 前者是进入操作时的等待时间，后者是单账号查询耗时。总览依次查询三个账号 |
| `network_error` | 网络或超时错误。稍后用单账号命令重试 |
| `access_rejected` | 额度接口拒绝了访问令牌。用单账号命令查看详情 |
| `login_expired` | CC Switch 判定刷新令牌失效。在交互终端运行对应的单账号命令（如 `cx plus`），确认后按设备码流程重新授权 |
| `invalid_response`、`query_failed` | 响应格式异常或其他查询失败。先看单账号命令的错误详情 |

判断查询结果看 `quota` 完成事件的 `outcome`。CC Switch 即使返回退出码 0，JSON 仍可能报告失败。日志保留最近 14 个 UTC 日期，每天最多两份 1 MiB 文件；下一次运行查询或切换时清理旧记录。日志包含账号别名，不保存令牌、设备码或原始响应。
