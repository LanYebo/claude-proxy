# Claude Proxy 使用指南

## 快速开始

### 1. 启动代理

```bash
cd claude-proxy

# 启动服务
bash start.sh start

# 查看状态
bash start.sh status

# 查看日志
bash start.sh logs
```

### 2. 配置系统代理

```bash
# 临时设置（当前终端有效）
export https_proxy=http://127.0.0.1:8080
export HTTP_PROXY=http://127.0.0.1:8080

# 验证设置
echo $https_proxy
```

### 3. 测试代理

```bash
# 测试健康检查
curl http://127.0.0.1:9090/health

# 查看统计
curl http://127.0.0.1:9090/stats
```

### 4. 使用 Claude Code

```bash
# 现在所有通过代理的请求都会自动处理 429 重试
claude "你好，帮我写一个排序函数"
```

## 日志文件说明

代理会创建三个日志文件：

### logs/proxy-request.log

记录所有请求的处理过程，包括重试：

```
2026-07-25 00:25:26 [INFO] [STARTUP] Proxy server starting on 127.0.0.1:8080
2026-07-25 00:26:00 [INFO] [START] POST-/v1/messages-123456-abc from 127.0.0.1
2026-07-25 00:26:01 [WARNING] [429] POST-/v1/messages-123456-abc - Retry 1/10, delay: 0.50s, reason: rate limited
2026-07-25 00:26:02 [INFO] [END] POST-/v1/messages-123456-abc - Status: 200, Retries: 1, Time: 1500ms
```

### logs/proxy-error.log

记录所有错误：

```
2026-07-25 00:26:00 [ERROR] [ERROR] POST-/v1/messages-123456-abc - TimeoutError: Connection timed out
```

### logs/proxy-access.log

类似 Nginx 格式的访问日志：

```
2026-07-25 00:26:00 127.0.0.1 - POST /v1/messages - START
2026-07-25 00:26:01 127.0.0.1 - POST /v1/messages - RETRY 1 (delay: 0.50s)
2026-07-25 00:26:02 127.0.0.1 - POST /v1/messages - 200 (1500ms, retries: 1)
```

## 监控指标

### 健康检查

```bash
curl http://127.0.0.1:9090/health
```

返回：
```json
{
  "status": "ok",
  "timestamp": 1784910369,
  "version": "1.0.0"
}
```

### 统计信息

```bash
curl http://127.0.0.1:9090/stats
```

返回：
```json
{
  "total_requests": 100,
  "total_responses": 98,
  "total_errors": 2,
  "total_retries": 15,
  "success_rate": 98.0,
  "status_codes": {"200": 95, "429": 3, "500": 2},
  "retry_counts": {"0": 85, "1": 10, "2": 3},
  "avg_response_time_ms": 1234.56,
  "uptime_seconds": 3600
}
```

### Prometheus 指标

```bash
curl http://127.0.0.1:9090/metrics
```

可用于 Grafana 监控。

## 配置修改

编辑 `config.json` 后需要重启代理：

```bash
# 修改配置
vim config.json

# 重启
bash start.sh restart
```

### 常用配置调整

#### 增加重试次数（更激进的重试）

```json
{
  "retry": {
    "max_retries": 20,
    "base_delay_seconds": 1
  }
}
```

#### 减少延迟（更快重试）

```json
{
  "retry": {
    "base_delay_seconds": 0.2,
    "max_delay_seconds": 30
  }
}
```

#### 更改代理端口

```json
{
  "proxy": {
    "port": 8888
  }
}
```

## 故障排查

### 1. 检查代理是否运行

```bash
bash start.sh status
```

### 2. 查看日志

```bash
# 实时查看日志
bash start.sh logs

# 查看错误日志
tail -f logs/proxy-error.log

# 查看最近的请求
tail -f logs/proxy-access.log
```

### 3. 测试代理连接

```bash
# 使用 curl 测试
curl -x http://127.0.0.1:8080 https://httpbin.org/status/200
```

### 4. 检查端口

```bash
# 查看监听端口
netstat -tlnp | grep 8080
# 或
ss -tlnp | grep 8080
```

### 5. 常见问题

**问题：连接被拒绝**

```bash
# 检查防火墙
sudo ufw status
sudo ufw allow 8080

# 检查 SELinux（CentOS/RHEL）
getenforce
```

**问题：代理不工作**

```bash
# 重启代理
bash start.sh restart

# 查看启动日志
cat proxy-daemon.log
```

## 开机自启动

### systemd 方式

创建 `/etc/systemd/system/claude-proxy.service`:

```ini
[Unit]
Description=Claude Code 429 Retry Proxy
After=network.target

[Service]
Type=simple
User=your-user
WorkingDirectory=/path/to/claude-proxy
ExecStart=/usr/bin/python3 /path/to/claude-proxy/proxy.py
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

启用：
```bash
sudo systemctl daemon-reload
sudo systemctl enable claude-proxy
sudo systemctl start claude-proxy
```

### crontab 方式

```bash
crontab -e

# 添加（@reboot 表示开机启动）
@reboot cd /path/to/claude-proxy && bash start.sh start
```

## 性能优化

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

## 安全建议

1. **仅监听本地**: 默认配置只监听 `127.0.0.1`
2. **不要暴露到公网**: 如果需要远程访问，使用 SSH 隧道
3. **定期清理日志**: 防止磁盘占满

```bash
# SSH 隧道示例（从远程机器访问）
ssh -L 8080:localhost:8080 user@proxy-server
```

## 停止代理

```bash
# 正常停止
bash start.sh stop

# 如果需要强制停止
kill -9 $(cat proxy.pid)
```

## 更新配置

```bash
# 查看当前配置
curl http://127.0.0.1:9090/config

# 修改后重启
bash start.sh restart
```

## 环境变量方式（可选）

虽然推荐使用配置文件，但也可以使用环境变量：

```bash
export PROXY_PORT=8888
export MAX_RETRIES=15
export TARGET_HOST=api.anthropic.com

python3 proxy.py
```

## 与其他工具配合

### 与 zsh/oh-my-zsh 配合

在 `~/.zshrc` 中添加：

```bash
# 自动设置代理
alias claude-proxy-start='export https_proxy=http://127.0.0.1:8080 && export HTTP_PROXY=http://127.0.0.1:8080 && echo "Proxy enabled"'
alias claude-proxy-stop='unset https_proxy && unset HTTP_PROXY && echo "Proxy disabled"'
```

使用：
```bash
claude-proxy-start
claude "your message"
claude-proxy-stop
```

### 与 tmux 配合

在 tmux 会话中设置代理：

```bash
# 在 tmux 中
export https_proxy=http://127.0.0.1:8080
claude "your message"
```

## 最佳实践

1. **始终在后台运行**: 使用 `bash start.sh start`
2. **定期检查日志**: 使用 `bash start.sh logs`
3. **监控错误率**: 使用 `curl http://127.0.0.1:9090/stats`
4. **合理配置重试**: 根据网络情况调整重试参数
5. **设置日志轮转**: 配置 `max_file_size_mb` 和 `backup_count`
