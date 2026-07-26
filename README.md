# Claude Code 429 Retry Proxy

零依赖、跨平台的 429 重试代理服务器，自动处理 Claude Code API 的速率限制错误。

## 特性

- ✅ **零依赖**: 仅使用 Python 标准库，无需 pip install
- ✅ **兼容性好**: 支持 Python 2.7+ 和 Python 3.x
- ✅ **配置驱动**: 所有配置通过 JSON 文件管理，无需环境变量
- ✅ **详细日志**: 三个独立日志文件（请求/错误/访问），支持轮转
- ✅ **监控指标**: Prometheus 格式指标输出
- ✅ **后台运行**: 支持守护进程模式

## 快速开始

### 1. 检查 Python 环境

```bash
# 检查 Python 版本（需要 2.7+ 或 3.x）
python --version
# 或
python3 --version
```

### 2. 启动代理

```bash
cd claude-proxy

# 前台运行（调试用）
python proxy.py

# 后台运行（生产环境）
python proxy.py --daemon

# 查看状态
python proxy.py --status

# 停止后台进程
python proxy.py --stop
```

### 3. 配置系统代理

```bash
# 临时设置（当前终端有效）
export https_proxy=http://127.0.0.1:8080
export HTTP_PROXY=http://127.0.0.1:8080

# 永久设置（添加到 ~/.bashrc 或 ~/.zshrc）
echo 'export https_proxy=http://127.0.0.1:8080' >> ~/.bashrc
echo 'export HTTP_PROXY=http://127.0.0.1:8080' >> ~/.bashrc
source ~/.bashrc
```

### 4. 运行 Claude Code

```bash
claude "你好，帮我写个函数"
```

## 配置说明

编辑 `config.json`:

### 代理设置

```json
{
  "proxy": {
    "host": "127.0.0.1",    // 监听地址
    "port": 8080            // 监听端口
  }
}
```

### 目标 API 设置

```json
{
  "target": {
    "host": "api.anthropic.com",  // 目标主机
    "port": 443,                   // 目标端口
    "protocol": "https"            // 协议 (https/http)
  }
}
```

### 重试设置

```json
{
  "retry": {
    "enabled": true,                    // 是否启用重试
    "max_retries": 10,                  // 最大重试次数
    "base_delay_seconds": 0.5,          // 基础延迟（秒）
    "max_delay_seconds": 300,           // 最大延迟（秒）
    "jitter_factor": 0.25,              // 抖动系数（0-1）
    "retryable_status_codes": [429, 503, 529],  // 可重试的状态码
    "retryable_methods": ["GET", "POST", "PUT", "DELETE", "PATCH"]
  }
}
```

### 超时设置

```json
{
  "timeout": {
    "connect_seconds": 30,    // 连接超时
    "request_seconds": 120,   // 请求超时
    "idle_seconds": 30        // 空闲超时
  }
}
```

### 日志设置

```json
{
  "logging": {
    "level": "INFO",                    // 日志级别 (DEBUG/INFO/WARNING/ERROR)
    "request_file": "logs/proxy-request.log",   // 请求日志文件
    "error_file": "logs/proxy-error.log",       // 错误日志文件
    "access_file": "logs/proxy-access.log",     // 访问日志文件
    "console": false,                   // 是否输出到控制台
    "max_file_size_mb": 10,             // 日志文件最大大小 (MB)
    "backup_count": 5                   // 保留的备份文件数量
  }
}
```

### 监控设置

```json
{
  "metrics": {
    "enabled": true,    // 是否启用指标服务器
    "port": 9090        // 指标服务器端口
  }
}
```

## 日志文件

代理会创建三个日志文件（位于 `logs/` 目录）：

### 1. proxy-request.log

详细记录每个请求的处理过程：

```
2026-07-24 10:00:00 [INFO] [START] POST- /v1/messages-123456-abc from 127.0.0.1
2026-07-24 10:00:01 [WARNING] [429] POST- /v1/messages-123456-abc - Retry 1/10, delay: 0.50s, reason: rate limited
2026-07-24 10:00:02 [INFO] [END] POST- /v1/messages-123456-abc - Status: 200, Retries: 1, Time: 1500ms
```

### 2. proxy-error.log

记录所有错误信息：

```
2026-07-24 10:00:00 [ERROR] [ERROR] POST- /v1/messages-123456-abc - TimeoutError: Connection timed out
2026-07-24 10:00:01 [ERROR] [500] POST- /v1/messages-123456-abc - Failed: server error, retries: 10, time: 30000ms
```

### 3. proxy-access.log

类似 Nginx 的访问日志格式：

```
2026-07-24 10:00:00 127.0.0.1 - POST /v1/messages - START
2026-07-24 10:00:01 127.0.0.1 - POST /v1/messages - RETRY 1 (delay: 0.50s)
2026-07-24 10:00:02 127.0.0.1 - POST /v1/messages - 200 (1500ms, retries: 1)
```

## 监控指标

### 查看统计信息

```bash
curl http://127.0.0.1:9090/stats
```

输出示例：

```json
{
  "total_requests": 100,
  "total_responses": 98,
  "total_errors": 2,
  "total_retries": 15,
  "success_rate": 98.0,
  "status_codes": {
    "200": 95,
    "429": 3,
    "500": 2
  },
  "retry_counts": {
    "0": 85,
    "1": 10,
    "2": 3,
    "3": 2
  },
  "avg_response_time_ms": 1234.56,
  "uptime_seconds": 3600
}
```

### Prometheus 指标

```bash
curl http://127.0.0.1:9090/metrics
```

### 健康检查

```bash
curl http://127.0.0.1:9090/health
```

## 命令行参数

```bash
# 显示帮助
python proxy.py --help

# 显示版本
python proxy.py --version

# 创建默认配置文件
python proxy.py --init-config

# 前台运行
python proxy.py

# 后台运行（守护进程）
python proxy.py --daemon

# 停止后台进程
python proxy.py --stop

# 查看运行状态
python proxy.py --status

# 使用自定义配置文件
python proxy.py --config /path/to/config.json
```

## systemd 服务配置

创建服务文件 `/etc/systemd/system/claude-proxy.service`:

```ini
[Unit]
Description=Claude Code 429 Retry Proxy
After=network.target

[Service]
Type=simple
User=your-user
Group=your-group
WorkingDirectory=/path/to/claude-proxy
ExecStart=/usr/bin/python3 /path/to/claude-proxy/proxy.py
Restart=always
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
```

启用服务：

```bash
sudo systemctl daemon-reload
sudo systemctl enable claude-proxy
sudo systemctl start claude-proxy
sudo systemctl status claude-proxy

# 查看日志
journalctl -u claude-proxy -f
```

## 故障排查

### 1. 检查代理是否运行

```bash
# 查看进程
ps aux | grep proxy.py

# 查看端口
netstat -tlnp | grep 8080
# 或
ss -tlnp | grep 8080
```

### 2. 测试代理连接

```bash
# 使用 curl 测试
curl -x http://127.0.0.1:8080 https://api.anthropic.com/v1/messages \
  -H "Authorization: Bearer YOUR_KEY" \
  -H "Content-Type: application/json" \
  -d '{"model":"claude-sonnet-4-20250514","max_tokens":100}'
```

### 3. 检查日志文件

```bash
# 查看实时日志
tail -f logs/proxy-error.log
tail -f logs/proxy-access.log

# 查看最近的错误
grep ERROR logs/proxy-error.log | tail -20
```

### 4. 常见问题

**问题：连接被拒绝**

```bash
# 检查防火墙
sudo ufw status
sudo ufw allow 8080
```

**问题：Python 版本太老**

```bash
# 检查版本
python --version

# 如果低于 2.7，尝试使用 python3
python3 proxy.py
```

**问题：SSL 证书错误**

```bash
# 在配置文件中禁用 SSL 验证（不推荐）
# 修改 target.protocol 为 "http"（如果 API 支持）
```

## 性能调优

### 高并发场景

```json
{
  "timeout": {
    "connect_seconds": 10,
    "request_seconds": 60
  },
  "retry": {
    "max_retries": 5,
    "base_delay_seconds": 0.3
  }
}
```

### 低延迟场景

```json
{
  "retry": {
    "max_retries": 3,
    "base_delay_seconds": 0.2,
    "max_delay_seconds": 10
  }
}
```

### 高可靠场景

```json
{
  "retry": {
    "max_retries": 20,
    "base_delay_seconds": 1,
    "max_delay_seconds": 600
  }
}
```

## 安全建议

1. **仅监听本地**: 默认配置只监听 `127.0.0.1`，不要暴露到公网
2. **防火墙限制**: 如果必须远程访问，使用防火墙限制源 IP
3. **日志轮转**: 定期清理日志文件，防止磁盘占满
4. **监控告警**: 配置错误率告警，及时发现异常

## 技术原理

### 重试策略

采用 **指数退避 + 抖动** 策略：

```
delay = base_delay * (2 ^ retry_count) + jitter
jitter = random(-delay * 0.25, delay * 0.25)
```

示例（base_delay=0.5s）：
- 第 1 次重试：0.5s ± 0.125s
- 第 2 次重试：1.0s ± 0.25s
- 第 3 次重试：2.0s ± 0.5s
- ...
- 最大不超过 max_delay

### 日志轮转

当日志文件超过 `max_file_size_mb` 时：
1. 删除最旧的备份（`.5`）
2. 重命名现有备份（`.4` → `.5`, `.3` → `.4`, ...）
3. 移动当前文件到 `.1`
4. 创建新文件继续写入

## 常见问题 (FAQ)

### Q1: 必须设置环境变量吗？

**是的**，Claude Code 通过 `https_proxy` 环境变量发现代理。有三种方式：

```bash
# 方式 1: 临时设置（当前终端有效）
export https_proxy=http://127.0.0.1:8080
claude "你好"

# 方式 2: 永久设置（添加到 ~/.bashrc）
echo 'export https_proxy=http://127.0.0.1:8080' >> ~/.bashrc
source ~/.bashrc

# 方式 3: 包装脚本（推荐，只影响 claude）
# 见下方 Q3
```

### Q2: 环境变量会影响其他程序吗？

**会！** 设置 `https_proxy` 后，所有遵循该环境变量的程序都会通过代理：

| 程序 | 影响 |
|------|------|
| npm/yarn | ⚠️ 可能变慢或失败 |
| curl/wget | ⚠️ 可能失败 |
| Node.js 应用 | ⚠️ 取决于应用 |
| Git | ⚠️ HTTP/HTTPS 请求 |

**解决方案**：使用 `NO_PROXY` 排除特定域名：

```bash
export https_proxy=http://127.0.0.1:8080
export NO_PROXY="localhost,127.0.0.1,registry.npmjs.org,*.github.com"
```

### Q3: 如何只让 Claude Code 使用代理？

**推荐：创建包装脚本**

```bash
# 创建脚本
cat > ~/bin/claude << 'EOF'
#!/bin/bash
export https_proxy=http://127.0.0.1:8080
export HTTP_PROXY=http://127.0.0.1:8080
exec claude "$@"
EOF
chmod +x ~/bin/claude

# 确保 ~/bin 在 PATH 中
echo 'export PATH="$HOME/bin:$PATH"' >> ~/.bashrc
source ~/.bashrc
```

**为什么可行？**

```
用户运行：claude "你好"
    ↓
实际执行：~/bin/claude (包装脚本)
    ↓
脚本设置：export https_proxy=...
    ↓
exec claude: 用 claude 进程替换脚本进程
    ↓
结果：只有 claude 继承代理环境变量，其他程序不受影响
```

### Q4: 环境变量是如何生效的？

**Shell 环境变量继承规则：**

```
父 Shell (你的终端)
    │
    ├── 子进程 1 (claude 包装脚本) → 继承父进程环境变量
    │       └── claude (exec 替换) → 继承脚本的环境变量 ✅
    │
    ├── 子进程 2 (npm) → 不继承脚本的环境变量 ❌
    └── 子进程 3 (curl) → 不继承脚本的环境变量 ❌
```

**关键规则：**
- ✅ 父进程的环境变量自动传递给子进程
- ❌ 子进程不能修改父进程的环境变量
- ❌ 兄弟进程之间不能共享环境变量

### Q5: 如何调试代理问题？

```bash
# 1. 检查代理是否运行
bash start.sh status

# 2. 检查环境变量
echo $https_proxy

# 3. 测试代理连接
curl -v -x http://127.0.0.1:8080 https://httpbin.org/status/200

# 4. 查看实时日志
bash start.sh logs

# 5. 查看统计信息
curl http://127.0.0.1:9090/stats

# 6. 前台运行（最详细输出）
bash start.sh stop
python3 proxy.py
```

### Q6: 代理支持哪些重试状态码？

默认重试以下状态码：
- `429` - Rate Limit (速率限制)
- `503` - Service Unavailable (服务不可用)
- `529` - Server Overloaded (服务器过载)

可在 `config.json` 中修改：

```json
{
  "retry": {
    "retryable_status_codes": [429, 503, 529, 502, 504]
  }
}
```

### Q7: 如何验证 429 重试是否工作？

```bash
# 1. 启动代理并查看日志
bash start.sh start
tail -f logs/proxy-request.log

# 2. 模拟 429 响应（需要修改测试代码）
# 或等待实际遇到速率限制

# 3. 观察日志输出
# 看到 "Retry X/10" 表示重试生效
```

## 许可证

MIT License
