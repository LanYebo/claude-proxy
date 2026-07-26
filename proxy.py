#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
Claude Code 429 Retry Proxy Server
非侵入式代理，自动处理 API 429 速率限制错误

兼容 Python 2.7+ 和 Python 3.x
无需任何第三方依赖

Usage:
    python proxy.py              # 前台运行
    python proxy.py --daemon     # 后台运行
    python proxy.py --stop       # 停止后台进程
    python proxy.py --status     # 查看状态
"""

from __future__ import print_function
import json
import os
import random
import signal
import socket
import socketserver
import ssl
import sys
import threading
import time
import argparse
from datetime import datetime

# Python 2/3 兼容的 HTTP 服务器导入
try:
    from http.server import BaseHTTPRequestHandler, HTTPServer
except ImportError:
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer

# ============================================================================
# 版本信息
# ============================================================================

__version__ = '1.0.0'
__author__ = 'Claude Proxy'
__description__ = 'Claude Code 429 Retry Proxy Server'

# ============================================================================
# 默认配置
# ============================================================================

DEFAULT_CONFIG = {
    "proxy": {
        "host": "127.0.0.1",
        "port": 8080
    },
    "target": {
        "host": "api.anthropic.com",
        "port": 443,
        "protocol": "https"
    },
    "retry": {
        "enabled": True,
        "max_retries": 10,
        "base_delay_seconds": 0.5,
        "max_delay_seconds": 300,
        "jitter_factor": 0.25,
        "retryable_status_codes": [429, 503, 529],
        "retryable_methods": ["GET", "POST", "PUT", "DELETE", "PATCH", "HEAD", "OPTIONS"]
    },
    "timeout": {
        "connect_seconds": 30,
        "request_seconds": 120,
        "idle_seconds": 30
    },
    "logging": {
        "level": "INFO",
        "request_file": "proxy-request.log",
        "error_file": "proxy-error.log",
        "access_file": "proxy-access.log",
        "console": False,
        "max_file_size_mb": 10,
        "backup_count": 5,
        "format": "%(asctime)s [%(levelname)s] %(message)s",
        "date_format": "%Y-%m-%d %H:%M:%S"
    },
    "metrics": {
        "enabled": True,
        "port": 9090
    }
}

# ============================================================================
# 全局变量
# ============================================================================

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
PID_FILE = os.path.join(SCRIPT_DIR, 'proxy.pid')
CONFIG_FILE = os.path.join(SCRIPT_DIR, 'config.json')

# 全局配置和日志
config = None
request_logger = None
error_logger = None
access_logger = None
start_time = None


# ============================================================================
# 配置管理
# ============================================================================

class Config(object):
    """配置管理器"""

    def __init__(self, config_path=None):
        self.config_path = config_path or CONFIG_FILE
        self.config = self._deep_copy(DEFAULT_CONFIG)
        self.load()

    def _deep_copy(self, obj):
        """深度复制字典"""
        if isinstance(obj, dict):
            return {k: self._deep_copy(v) for k, v in obj.items()}
        elif isinstance(obj, list):
            return [self._deep_copy(i) for i in obj]
        return obj

    def _merge(self, base, override):
        """递归合并配置"""
        result = self._deep_copy(base)
        for key, value in override.items():
            if key in result and isinstance(value, dict) and isinstance(result[key], dict):
                result[key] = self._merge(result[key], value)
            else:
                result[key] = self._deep_copy(value)
        return result

    def load(self):
        """加载配置文件"""
        if os.path.exists(self.config_path):
            try:
                with open(self.config_path, 'r', encoding='utf-8') as f:
                    user_config = json.load(f)
                    self.config = self._merge(self.config, user_config)
            except Exception as e:
                print("ERROR: Failed to load config from %s: %s" % (self.config_path, e), file=sys.stderr)
        else:
            self.save()
            print("INFO: Created default config file: %s" % self.config_path)

    def save(self):
        """保存配置文件"""
        config_dir = os.path.dirname(self.config_path)
        if config_dir and not os.path.exists(config_dir):
            os.makedirs(config_dir)
        with open(self.config_path, 'w', encoding='utf-8') as f:
            json.dump(self.config, f, indent=2, ensure_ascii=False)

    def get(self, *keys):
        """获取配置值"""
        result = self.config
        for key in keys:
            if isinstance(result, dict):
                result = result.get(key)
            else:
                return None
        return result

    def get_all(self):
        """获取完整配置"""
        return self._deep_copy(self.config)


# ============================================================================
# 日志系统
# ============================================================================

class RotatingFileHandler(object):
    """简单的日志文件轮转处理器（兼容 Python 2.7）"""

    def __init__(self, filename, max_bytes=10*1024*1024, backup_count=5):
        self.filename = filename
        self.max_bytes = max_bytes
        self.backup_count = backup_count
        self.file = None
        self._open()

    def _open(self):
        """打开日志文件"""
        self.file = open(self.filename, 'a', encoding='utf-8')

    def _should_rotate(self):
        """检查是否需要轮转"""
        try:
            if os.path.exists(self.filename):
                return os.path.getsize(self.filename) >= self.max_bytes
        except:
            pass
        return False

    def _rotate(self):
        """轮转日志文件"""
        if self.file:
            self.file.close()

        # 删除最旧的备份
        oldest = '%s.%d' % (self.filename, self.backup_count)
        if os.path.exists(oldest):
            os.remove(oldest)

        # 轮转现有备份
        for i in range(self.backup_count - 1, 0, -1):
            src = '%s.%d' % (self.filename, i)
            dst = '%s.%d' % (self.filename, i + 1)
            if os.path.exists(src):
                os.rename(src, dst)

        # 移动当前文件到 .1
        if os.path.exists(self.filename):
            os.rename(self.filename, '%s.1' % self.filename)

        # 打开新文件
        self._open()

    def write(self, message):
        """写入日志"""
        if self._should_rotate():
            self._rotate()
        if self.file:
            self.file.write(message)
            self.file.flush()

    def close(self):
        """关闭文件"""
        if self.file:
            self.file.close()
            self.file = None


class SimpleLogger(object):
    """简单的日志记录器（不依赖 logging 模块）"""

    LEVELS = {
        'DEBUG': 0,
        'INFO': 1,
        'WARNING': 2,
        'ERROR': 3,
        'CRITICAL': 4
    }

    def __init__(self, name, level='INFO', handler=None, formatter=None):
        self.name = name
        self.level = self.LEVELS.get(level.upper(), 1)
        self.handler = handler
        self.formatter = formatter or '%(asctime)s [%(levelname)s] %(message)s'

    def _format(self, level, message):
        """格式化日志消息"""
        now = datetime.now().strftime('%Y-%m-%d %H:%M:%S')
        return self.formatter.replace('%(asctime)s', now).replace(
            '%(levelname)s', level).replace('%(message)s', message)

    def _write(self, level, message):
        """写入日志"""
        if self.LEVELS.get(level, 1) < self.level:
            return

        formatted = self._format(level, message) + '\n'

        if self.handler:
            self.handler.write(formatted)

        # 始终输出到 stderr（用于调试）
        if level in ('ERROR', 'CRITICAL'):
            sys.stderr.write(formatted)
            sys.stderr.flush()

    def debug(self, message):
        self._write('DEBUG', message)

    def info(self, message):
        self._write('INFO', message)

    def warning(self, message):
        self._write('WARNING', message)

    def error(self, message):
        self._write('ERROR', message)

    def critical(self, message):
        self._write('CRITICAL', message)


def setup_logging(cfg):
    """设置日志系统"""
    global request_logger, error_logger, access_logger

    log_level = cfg.get('logging', 'level') or 'INFO'
    log_format = cfg.get('logging', 'format')
    date_format = cfg.get('logging', 'date_format')
    max_size = (cfg.get('logging', 'max_file_size_mb') or 10) * 1024 * 1024
    backup_count = cfg.get('logging', 'backup_count') or 5
    to_console = cfg.get('logging', 'console') or False

    # 创建日志目录
    log_files = ['request_file', 'error_file', 'access_file']
    for key in log_files:
        filename = cfg.get('logging', key)
        if filename:
            log_path = os.path.join(SCRIPT_DIR, filename)
            log_dir = os.path.dirname(log_path)
            if log_dir and not os.path.exists(log_dir):
                os.makedirs(log_dir)

    # 创建请求日志（详细记录每个请求）
    request_file = cfg.get('logging', 'request_file')
    if request_file:
        request_logger = SimpleLogger(
            'request',
            level='DEBUG',
            handler=RotatingFileHandler(
                os.path.join(SCRIPT_DIR, request_file),
                max_bytes=max_size,
                backup_count=backup_count
            ),
            formatter='%(asctime)s [%(levelname)s] %(message)s'
        )

    # 创建错误日志（只记录错误）
    error_file = cfg.get('logging', 'error_file')
    if error_file:
        error_logger = SimpleLogger(
            'error',
            level='DEBUG',
            handler=RotatingFileHandler(
                os.path.join(SCRIPT_DIR, error_file),
                max_bytes=max_size,
                backup_count=backup_count
            ),
            formatter='%(asctime)s [%(levelname)s] %(message)s'
        )

    # 创建访问日志（类似 Nginx access log）
    access_file = cfg.get('logging', 'access_file')
    if access_file:
        access_logger = SimpleLogger(
            'access',
            level='INFO',
            handler=RotatingFileHandler(
                os.path.join(SCRIPT_DIR, access_file),
                max_bytes=max_size,
                backup_count=backup_count
            ),
            formatter='%(asctime)s %(message)s'
        )

    # 打印启动信息到控制台
    print("INFO: Logging configured:")
    if request_file:
        print("  - Request log: %s" % os.path.join(SCRIPT_DIR, request_file))
    if error_file:
        print("  - Error log:   %s" % os.path.join(SCRIPT_DIR, error_file))
    if access_file:
        print("  - Access log:  %s" % os.path.join(SCRIPT_DIR, access_file))


def log_request(message, level='INFO'):
    """记录请求日志"""
    if request_logger:
        request_logger.info(message)


def log_error(message, level='ERROR'):
    """记录错误日志"""
    if error_logger:
        error_logger.error(message)


def log_access(message):
    """记录访问日志"""
    if access_logger:
        access_logger.info(message)


# ============================================================================
# 监控指标
# ============================================================================

class MetricsCollector(object):
    """指标收集器（线程安全）"""

    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self.total_requests = 0
            self.total_responses = 0
            self.total_errors = 0
            self.total_retries = 0
            self.status_codes = {}
            self.retry_counts = {}
            self.response_times = []
            self.last_request_time = None
            self.requests_by_method = {}
            self.requests_by_path = {}

    def record_request(self, method, path):
        with self._lock:
            self.total_requests += 1
            self.last_request_time = time.time()

            # 按方法统计
            self.requests_by_method[method] = self.requests_by_method.get(method, 0) + 1

            # 按路径统计（只记录前 100 个不同路径）
            path_key = path.split('?')[0] if len(self.requests_by_path) < 100 else None
            if path_key:
                self.requests_by_path[path_key] = self.requests_by_path.get(path_key, 0) + 1

    def record_response(self, status_code, retry_count, response_time_ms):
        with self._lock:
            self.total_responses += 1
            self.status_codes[status_code] = self.status_codes.get(status_code, 0) + 1
            self.retry_counts[retry_count] = self.retry_counts.get(retry_count, 0) + 1
            if retry_count > 0:
                self.total_retries += 1
            if status_code >= 400:
                self.total_errors += 1

            # 记录响应时间
            self.response_times.append(response_time_ms)
            if len(self.response_times) > 1000:
                self.response_times.pop(0)

    def record_error(self):
        with self._lock:
            self.total_errors += 1

    def get_stats(self):
        with self._lock:
            avg_time = sum(self.response_times) / len(self.response_times) if self.response_times else 0
            min_time = min(self.response_times) if self.response_times else 0
            max_time = max(self.response_times) if self.response_times else 0

            return {
                'total_requests': self.total_requests,
                'total_responses': self.total_responses,
                'total_errors': self.total_errors,
                'total_retries': self.total_retries,
                'success_rate': round((self.total_responses - self.total_errors) / max(self.total_responses, 1) * 100, 2),
                'status_codes': dict(self.status_codes),
                'retry_counts': dict(self.retry_counts),
                'requests_by_method': dict(self.requests_by_method),
                'avg_response_time_ms': round(avg_time, 2),
                'min_response_time_ms': round(min_time, 2),
                'max_response_time_ms': round(max_time, 2),
                'uptime_seconds': int(time.time() - start_time) if start_time else 0,
                'last_request': self.last_request_time
            }

    def get_prometheus(self):
        stats = self.get_stats()
        lines = [
            '# HELP claude_proxy_requests_total Total requests',
            '# TYPE claude_proxy_requests_total counter',
            'claude_proxy_requests_total %d' % stats['total_requests'],
            '',
            '# HELP claude_proxy_responses_total Total responses',
            '# TYPE claude_proxy_responses_total counter',
            'claude_proxy_responses_total %d' % stats['total_responses'],
            '',
            '# HELP claude_proxy_errors_total Total errors',
            '# TYPE claude_proxy_errors_total counter',
            'claude_proxy_errors_total %d' % stats['total_errors'],
            '',
            '# HELP claude_proxy_retries_total Total retries',
            '# TYPE claude_proxy_retries_total counter',
            'claude_proxy_retries_total %d' % stats['total_retries'],
            '',
            '# HELP claude_proxy_success_rate Success rate percentage',
            '# TYPE claude_proxy_success_rate gauge',
            'claude_proxy_success_rate %f' % stats['success_rate'],
            '',
            '# HELP claude_proxy_avg_response_time_ms Average response time',
            '# TYPE claude_proxy_avg_response_time_ms gauge',
            'claude_proxy_avg_response_time_ms %f' % stats['avg_response_time_ms'],
            '',
            '# HELP claude_proxy_status_codes Status codes',
            '# TYPE claude_proxy_status_codes counter',
        ]
        for code, count in stats['status_codes'].items():
            lines.append('claude_proxy_status_codes{code="%s"} %d' % (code, count))

        lines.extend([
            '',
            '# HELP claude_proxy_retry_counts Retry count distribution',
            '# TYPE claude_proxy_retry_counts counter',
        ])
        for count, occurrences in stats['retry_counts'].items():
            lines.append('claude_proxy_retry_counts{retries="%s"} %d' % (count, occurrences))

        lines.extend([
            '',
            '# HELP claude_proxy_uptime_seconds Server uptime',
            '# TYPE claude_proxy_uptime_seconds counter',
            'claude_proxy_uptime_seconds %d' % stats['uptime_seconds'],
        ])

        return '\n'.join(lines)


metrics = MetricsCollector()


# ============================================================================
# 重试管理器
# ============================================================================

class RetryManager(object):
    """重试管理器"""

    def __init__(self):
        self._lock = threading.Lock()
        self.states = {}
        self.max_states = 10000  # 防止内存泄漏

    def should_retry(self, status_code, method, retry_count):
        """判断是否应该重试"""
        cfg = config

        if not cfg.get('retry', 'enabled'):
            return False, 'retry disabled'

        retryable_codes = cfg.get('retry', 'retryable_status_codes') or [429]
        if status_code not in retryable_codes:
            return False, 'status %d not retryable' % status_code

        retryable_methods = cfg.get('retry', 'retryable_methods') or ['GET', 'POST']
        if method not in retryable_methods:
            return False, 'method %s not retryable' % method

        max_retries = cfg.get('retry', 'max_retries') or 10
        if retry_count >= max_retries:
            return False, 'max retries (%d) exceeded' % max_retries

        return True, None

    def calculate_delay(self, retry_count):
        """计算延迟时间（指数退避 + 抖动）"""
        cfg = config

        base_delay = cfg.get('retry', 'base_delay_seconds') or 0.5
        max_delay = cfg.get('retry', 'max_delay_seconds') or 300
        jitter = cfg.get('retry', 'jitter_factor') or 0.25

        # 指数退避
        delay = base_delay * (2 ** retry_count)

        # 添加抖动
        jitter_range = delay * jitter
        delay += random.uniform(-jitter_range, jitter_range)

        return min(max(delay, base_delay), max_delay)

    def get_state(self, request_id):
        with self._lock:
            return self.states.get(request_id)

    def update_state(self, request_id):
        with self._lock:
            if request_id not in self.states:
                self.states[request_id] = {'count': 0, 'total_delay': 0, 'first_attempt': time.time()}
            self.states[request_id]['count'] += 1
            self.states[request_id]['last_attempt'] = time.time()
            return self.states[request_id]

    def cleanup(self, request_id):
        with self._lock:
            self.states.pop(request_id, None)

            # 如果状态太多，清理最旧的
            if len(self.states) > self.max_states:
                oldest_id = min(self.states.keys(),
                               key=lambda k: self.states[k].get('last_attempt', 0))
                self.states.pop(oldest_id, None)

    def get_stats(self):
        with self._lock:
            active = len([s for s in self.states.values() if s['count'] > 0])
            return {
                'active_retries': active,
                'total_states': len(self.states)
            }


retry_manager = RetryManager()


# ============================================================================
# HTTP 代理处理器
# ============================================================================

class ProxyHandler(BaseHTTPRequestHandler):
    """HTTP 代理请求处理器"""

    protocol_version = 'HTTP/1.1'
    server_version = 'ClaudeProxy/%s' % __version__
    sys_version = ''

    def log_message(self, format, *args):
        """重写日志输出（抑制默认日志）"""
        pass

    def version_string(self):
        """返回服务器版本字符串"""
        return 'ClaudeProxy/%s' % __version__

    def generate_request_id(self):
        """生成唯一请求 ID"""
        return '%s-%s-%d-%x' % (
            self.command,
            self.path[:30].replace('/', '_').replace('?', '_'),
            int(time.time() * 1000) % 1000000,
            random.randint(0, 0xFFFFFF)
        )

    def get_client_ip(self):
        """获取客户端 IP"""
        if self.headers.get('X-Forwarded-For'):
            return self.headers.get('X-Forwarded-For').split(',')[0].strip()
        return self.client_address[0]

    def handle_request(self, retry_count=0, request_id=None, request_body=None, start_time=None):
        """处理请求（支持重试）"""
        is_first_attempt = request_id is None
        if is_first_attempt:
            request_id = self.generate_request_id()
            start_time = time.time()

        cfg = config
        client_ip = self.get_client_ip()

        # 记录请求开始
        if is_first_attempt:
            log_access('%s - %s %s - START' % (client_ip, self.command, self.path))
            log_request('[START] %s %s %s from %s' % (request_id, self.command, self.path, client_ip))
            metrics.record_request(self.command, self.path)

        target_host = cfg.get('target', 'host') or 'api.anthropic.com'
        target_port = cfg.get('target', 'port') or 443
        target_protocol = cfg.get('target', 'protocol') or 'https'
        connect_timeout = cfg.get('timeout', 'connect_seconds') or 30
        request_timeout = cfg.get('timeout', 'request_seconds') or 120

        conn = None
        try:
            # 创建连接
            if target_protocol == 'https':
                context = ssl.create_default_context()
                conn = context.wrap_socket(
                    socket.create_connection((target_host, target_port), timeout=connect_timeout),
                    server_hostname=target_host
                )
            else:
                conn = socket.create_connection((target_host, target_port), timeout=connect_timeout)

            conn.settimeout(request_timeout)

            # 构建 HTTP 请求头
            request_lines = [
                '%s %s HTTP/1.1' % (self.command, self.path),
                'Host: %s' % target_host,
                'Connection: close',
            ]

            # 转发请求头
            skip_headers = ('host', 'connection', 'proxy-connection',
                           'transfer-encoding', 'upgrade', 'keep-alive')
            for key, value in self.headers.items():
                if key.lower() not in skip_headers:
                    request_lines.append('%s: %s' % (key, value))

            # 获取请求体
            if request_body is None:
                content_length = self.headers.get('Content-Length')
                if content_length:
                    request_body = self.rfile.read(int(content_length))
                else:
                    request_body = b''

            # 发送请求
            header_data = ('\r\n'.join(request_lines) + '\r\n\r\n').encode('utf-8')
            conn.sendall(header_data)
            if request_body:
                conn.sendall(request_body)

            # 接收响应
            response_data = self._read_response(conn)

            # 解析状态码
            status_line = response_data.split(b'\r\n')[0].decode('utf-8', errors='ignore')
            status_parts = status_line.split()
            status_code = int(status_parts[1]) if len(status_parts) > 1 else 0

            # 计算响应时间
            response_time_ms = (time.time() - start_time) * 1000

            # 检查是否需要重试
            should_retry, reason = retry_manager.should_retry(
                status_code, self.command, retry_count
            )

            if should_retry:
                delay = retry_manager.calculate_delay(retry_count)
                state = retry_manager.update_state(request_id)

                log_request('[%d] %s - Retry %d/%d, delay: %.2fs, reason: %s' % (
                    status_code, request_id, state['count'],
                    cfg.get('retry', 'max_retries') or 10,
                    delay, reason or 'rate limited'
                ))

                log_access('%s - %s %s - RETRY %d (delay: %.2fs)' % (
                    client_ip, self.command, self.path, state['count'], delay
                ))

                metrics.record_response(status_code, retry_count, response_time_ms)

                # 关闭连接
                conn.close()

                # 延迟后重试
                time.sleep(delay)
                return self.handle_request(
                    retry_count=retry_count + 1,
                    request_id=request_id,
                    request_body=request_body,
                    start_time=start_time
                )
            else:
                retry_manager.cleanup(request_id)

                # 记录最终结果
                if status_code >= 400:
                    log_error('[%d] %s - Failed: %s, retries: %d, time: %.0fms' % (
                        status_code, request_id, reason or 'unknown', retry_count, response_time_ms
                    ))
                    log_access('%s - %s %s - ERROR %d (%.0fms)' % (
                        client_ip, self.command, self.path, status_code, response_time_ms
                    ))
                else:
                    log_access('%s - %s %s - %d (%.0fms, retries: %d)' % (
                        client_ip, self.command, self.path, status_code, response_time_ms, retry_count
                    ))

                log_request('[END] %s - Status: %d, Retries: %d, Time: %.0fms' % (
                    request_id, status_code, retry_count, response_time_ms
                ))

                metrics.record_response(status_code, retry_count, response_time_ms)

                # 发送响应给客户端
                self._send_response(response_data)

        except Exception as e:
            retry_manager.cleanup(request_id)
            error_msg = '%s: %s' % (type(e).__name__, e)
            log_error('[ERROR] %s - %s' % (request_id, error_msg))
            log_access('%s - %s %s - EXCEPTION: %s' % (client_ip, self.command, self.path, error_msg))
            metrics.record_error()

            if not self.headers_sent:
                self.send_error(502, 'Proxy Error: %s' % str(e))

        finally:
            if conn:
                try:
                    conn.close()
                except:
                    pass

    def _read_response(self, conn):
        """读取完整 HTTP 响应"""
        response = b''
        timeout = config.get('timeout', 'request_seconds') or 120

        while True:
            try:
                conn.settimeout(5)  # 短时超时用于检测连接结束
                chunk = conn.recv(65536)
                if not chunk:
                    break
                response += chunk

                # 检查是否接收完头部
                header_end = response.find(b'\r\n\r\n')
                if header_end >= 0 and b'\r\n\r\n' in response:
                    headers_str = response[:header_end].decode('utf-8', errors='ignore').lower()

                    # 检查是否是 chunked 编码
                    if 'transfer-encoding: chunked' in headers_str:
                        # 对于 chunked 编码，继续读取直到结束
                        continue

                    # 检查 Content-Length
                    content_length = None
                    for line in headers_str.split('\r\n'):
                        if line.startswith('content-length:'):
                            content_length = int(line.split(':')[1].strip())
                            break

                    if content_length is not None:
                        body_start = header_end + 4
                        if len(response) - body_start >= content_length:
                            break

            except socket.timeout:
                break
            except Exception as e:
                log_error('Read response error: %s' % e)
                break

        return response

    def _send_response(self, response_data):
        """发送响应给客户端"""
        try:
            # 解析状态行
            lines = response_data.split(b'\r\n')
            if lines:
                status_line = lines[0].decode('utf-8', errors='ignore')
                status_parts = status_line.split()
                status_code = int(status_parts[1]) if len(status_parts) > 1 else 200
                status_text = ' '.join(status_parts[2:]) if len(status_parts) > 2 else ''

                # 发送状态行
                self.send_response(status_code, status_text)

                # 发送响应头
                header_end = response_data.find(b'\r\n\r\n')
                if header_end >= 0:
                    headers_str = lines[1:header_end // len(b'\r\n') + 1]
                    for line in headers_str:
                        if line and b':' in line:
                            try:
                                line_str = line.decode('utf-8', errors='ignore')
                                key, value = line_str.split(':', 1)
                                key = key.strip()
                                value = value.strip()
                                if key.lower() not in ('transfer-encoding', 'connection'):
                                    self.send_header(key, value)
                            except:
                                pass

                    self.end_headers()

                    # 发送响应体
                    self.wfile.write(response_data[header_end + 4:])

        except Exception as e:
            log_error('Send response error: %s' % e)

    def do_CONNECT(self):
        """处理 HTTPS CONNECT 请求（建立隧道）"""
        client_ip = self.get_client_ip()
        request_id = self.generate_request_id()

        log_request('[CONNECT] %s from %s' % (self.path, client_ip))
        start_time = time.time()

        try:
            # 解析目标主机和端口
            host_port = self.path.split(':')
            target_host = host_port[0]
            target_port = int(host_port[1]) if len(host_port) > 1 else 443

            # 创建到目标的连接（注意：不要 wrap_socket，让客户端和服务器直接 SSL 握手）
            target_conn = socket.create_connection((target_host, target_port), timeout=30)
            target_conn.settimeout(120)

            # 回复客户端 200 Connection Established
            response = b'HTTP/1.1 200 Connection Established\r\nServer: ClaudeProxy/%s\r\n\r\n' % __version__.encode('utf-8')
            self.request.sendall(response)

            # 设置客户端 socket 超时
            client_conn = self.request
            client_conn.settimeout(5)

            # 使用 select 进行高效双向转发
            import select
            connections = [client_conn, target_conn]

            while True:
                # 等待任一 socket 可读
                try:
                    readable, _, _ = select.select(connections, [], [], 5)
                except select.error:
                    break

                for sock in readable:
                    try:
                        data = sock.recv(65536)
                        if not data:
                            # 一方关闭，结束转发
                            return

                        # 转发到另一方
                        if sock is client_conn:
                            target_conn.sendall(data)
                        else:
                            client_conn.sendall(data)
                    except socket.error:
                        return

            log_request('[CONNECT END] %s - Closed after %.1fs' % (request_id, time.time() - start_time))

        except Exception as e:
            log_error('[CONNECT ERROR] %s - %s' % (request_id, e))
            if not self.headers_sent:
                self.send_error(502, 'CONNECT Error: %s' % str(e))

    def _handle_method(self):
        """通用方法处理器"""
        self.handle_request()

    do_GET = _handle_method
    do_POST = _handle_method
    do_PUT = _handle_method
    do_DELETE = _handle_method
    do_PATCH = _handle_method
    do_HEAD = _handle_method
    do_OPTIONS = _handle_method


# ============================================================================
# 指标服务器
# ============================================================================

class MetricsHandler(BaseHTTPRequestHandler):
    """指标 HTTP 处理器"""

    def log_message(self, format, *args):
        pass

    def version_string(self):
        return 'MetricsProxy/%s' % __version__

    def do_GET(self):
        if self.path == '/metrics':
            self.send_response(200)
            self.send_header('Content-Type', 'text/plain; charset=utf-8')
            self.end_headers()
            self.wfile.write(metrics.get_prometheus().encode('utf-8'))

        elif self.path == '/stats':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            stats = metrics.get_stats()
            retry_stats = retry_manager.get_stats()
            stats['retry_manager'] = retry_stats
            self.wfile.write(json.dumps(stats, indent=2).encode('utf-8'))

        elif self.path == '/health':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps({
                'status': 'ok',
                'timestamp': int(time.time()),
                'version': __version__
            }).encode('utf-8'))

        elif self.path == '/config':
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self.end_headers()
            self.wfile.write(json.dumps(config.get_all(), indent=2).encode('utf-8'))

        else:
            self.send_response(404)
            self.send_header('Content-Type', 'text/plain')
            self.end_headers()
            self.wfile.write(b'Not Found\n\nAvailable endpoints:\n  /health\n  /stats\n  /metrics\n  /config\n')


def run_metrics_server():
    """运行指标服务器"""
    if not config.get('metrics', 'enabled'):
        return None

    port = config.get('metrics', 'port') or 9090
    host = config.get('proxy', 'host') or '127.0.0.1'

    class MetricsServer(HTTPServer):
        allow_reuse_address = True

    try:
        server = MetricsServer((host, port), MetricsHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        print("INFO: Metrics server running on http://%s:%d" % (host, port))
        print("  - Stats:   http://%s:%d/stats" % (host, port))
        print("  - Health:  http://%s:%d/health" % (host, port))
        print("  - Metrics: http://%s:%d/metrics" % (host, port))
        print("  - Config:  http://%s:%d/config" % (host, port))

        return server
    except Exception as e:
        print("WARN: Failed to start metrics server: %s" % e)
        return None


# ============================================================================
# 主程序
# ============================================================================

class ThreadedHTTPServer(socketserver.ThreadingMixIn, HTTPServer):
    """线程化 HTTP 服务器"""
    daemon_threads = True
    allow_reuse_address = True


def print_banner():
    """打印启动横幅"""
    print('''
╔═══════════════════════════════════════════════════════════╗
║           Claude Code 429 Retry Proxy Server              ║
║              Version: %-10s                            ║
║         Compatible: Python 2.7+ / 3.x                    ║
╚═══════════════════════════════════════════════════════════╝
''' % __version__)


def print_config():
    """打印配置信息"""
    proxy_host = config.get('proxy', 'host') or '127.0.0.1'
    proxy_port = config.get('proxy', 'port') or 8080
    target_host = config.get('target', 'host') or 'api.anthropic.com'
    target_port = config.get('target', 'port') or 443
    target_protocol = config.get('target', 'protocol') or 'https'
    max_retries = config.get('retry', 'max_retries') or 10
    base_delay = config.get('retry', 'base_delay_seconds') or 0.5
    max_delay = config.get('retry', 'max_delay_seconds') or 300

    print('Configuration:')
    print('  Proxy:')
    print('    - Listen:     %s:%d' % (proxy_host, proxy_port))
    print('  Target:')
    print('    - Host:       %s' % target_host)
    print('    - Port:       %d' % target_port)
    print('    - Protocol:   %s' % target_protocol)
    print('  Retry:')
    print('    - Enabled:    %s' % ('Yes' if config.get('retry', 'enabled') else 'No'))
    print('    - Max:        %d' % max_retries)
    print('    - Base Delay: %.2fs' % base_delay)
    print('    - Max Delay:  %.0fs' % max_delay)
    print('  Retryable Codes: %s' % (config.get('retry', 'retryable_status_codes') or [429]))
    print()
    print('Usage:')
    print('  export https_proxy=http://%s:%d' % (proxy_host, proxy_port))
    print('  export HTTP_PROXY=http://%s:%d' % (proxy_host, proxy_port))
    print('  claude "your message"')
    print()
    print('Logs:')
    if config.get('logging', 'request_file'):
        print('  - Request: %s' % os.path.join(SCRIPT_DIR, config.get('logging', 'request_file')))
    if config.get('logging', 'error_file'):
        print('  - Error:   %s' % os.path.join(SCRIPT_DIR, config.get('logging', 'error_file')))
    if config.get('logging', 'access_file'):
        print('  - Access:  %s' % os.path.join(SCRIPT_DIR, config.get('logging', 'access_file')))
    print()
    print('=' * 63)


def get_pid():
    """获取 PID 文件中的进程 ID"""
    if os.path.exists(PID_FILE):
        try:
            with open(PID_FILE, 'r') as f:
                return int(f.read().strip())
        except:
            pass
    return None


def is_running(pid):
    """检查进程是否运行"""
    if pid is None:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def daemonize():
    """守护进程化"""
    # 第一次 fork
    pid = os.fork()
    if pid > 0:
        sys.exit(0)

    # 创建新会话
    os.setsid()

    # 第二次 fork
    pid = os.fork()
    if pid > 0:
        sys.exit(0)

    # 重定向标准文件描述符
    sys.stdin = open('/dev/null', 'r')
    sys.stdout = open('/dev/null', 'w')
    sys.stderr = open('/dev/null', 'w')

    # 写入 PID 文件
    with open(PID_FILE, 'w') as f:
        f.write(str(os.getpid()))


def stop_daemon():
    """停止守护进程"""
    pid = get_pid()
    if pid and is_running(pid):
        os.kill(pid, signal.SIGTERM)
        # 等待进程结束
        for _ in range(10):
            time.sleep(0.5)
            if not is_running(pid):
                break
        else:
            os.kill(pid, signal.SIGKILL)

        # 删除 PID 文件
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)

        print("INFO: Proxy server stopped (PID: %d)" % pid)
        return True
    else:
        print("INFO: Proxy server is not running")
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        return False


def show_status():
    """显示状态"""
    pid = get_pid()
    if pid and is_running(pid):
        print("Proxy server is running (PID: %d)" % pid)
        print()

        # 尝试获取统计信息
        import urllib
        try:
            port = config.get('metrics', 'port') or 9090
            host = config.get('proxy', 'host') or '127.0.0.1'

            # Python 2/3 兼容的 HTTP 请求
            try:
                from urllib.request import urlopen
            except ImportError:
                from urllib2 import urlopen

            response = urlopen('http://%s:%d/stats' % (host, port), timeout=5)
            stats = json.loads(response.read().decode('utf-8'))

            print("Statistics:")
            print("  Total Requests:    %d" % stats['total_requests'])
            print("  Total Responses:   %d" % stats['total_responses'])
            print("  Total Errors:      %d" % stats['total_errors'])
            print("  Total Retries:     %d" % stats['total_retries'])
            print("  Success Rate:      %.2f%%" % stats['success_rate'])
            print("  Avg Response Time: %.2fms" % stats['avg_response_time_ms'])
            print("  Uptime:            %ds" % stats['uptime_seconds'])
        except Exception as e:
            print("Failed to get stats: %s" % e)

        return True
    else:
        print("Proxy server is not running")
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        return False


def main():
    """主函数"""
    global config, start_time

    # 解析命令行参数
    parser = argparse.ArgumentParser(description='Claude Code 429 Retry Proxy Server')
    parser.add_argument('--version', action='version', version='%%(prog)s %s' % __version__)
    parser.add_argument('--config', '-c', type=str, help='Config file path')
    parser.add_argument('--daemon', '-d', action='store_true', help='Run as daemon')
    parser.add_argument('--stop', action='store_true', help='Stop daemon')
    parser.add_argument('--status', action='store_true', help='Show status')
    parser.add_argument('--init-config', action='store_true', help='Create default config and exit')

    args = parser.parse_args()

    # 加载配置
    config = Config(args.config)

    # --init-config: 创建默认配置并退出
    if args.init_config:
        print("INFO: Default config created: %s" % CONFIG_FILE)
        return 0

    # --stop: 停止守护进程
    if args.stop:
        return 0 if stop_daemon() else 1

    # --status: 显示状态
    if args.status:
        return 0 if show_status() else 1

    # 检查是否已经在运行
    if args.daemon:
        pid = get_pid()
        if pid and is_running(pid):
            print("ERROR: Proxy server is already running (PID: %d)" % pid)
            return 1

    # 打印横幅
    print_banner()

    # 设置日志
    setup_logging(config)

    # 打印配置
    print_config()

    # 启动指标服务器
    metrics_server = run_metrics_server()

    # 守护进程化
    if args.daemon:
        daemonize()
        # 重新设置日志（守护进程后）
        setup_logging(config)

    start_time = time.time()

    # 创建代理服务器
    proxy_host = config.get('proxy', 'host') or '127.0.0.1'
    proxy_port = config.get('proxy', 'port') or 8080

    server = ThreadedHTTPServer((proxy_host, proxy_port), ProxyHandler)

    # 信号处理
    def shutdown(signum, frame):
        log_request('[SHUTDOWN] Received signal %d, shutting down...' % signum)
        server.shutdown()
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        sys.exit(0)

    global signal
    import signal
    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    # 写入 PID 文件（如果不是守护进程模式）
    if not args.daemon:
        with open(PID_FILE, 'w') as f:
            f.write(str(os.getpid()))

    log_request('[STARTUP] Proxy server starting on %s:%d' % (proxy_host, proxy_port))
    print()
    print("INFO: Proxy server started on %s:%d" % (proxy_host, proxy_port))
    print("INFO: Press Ctrl+C to stop")
    print()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        if os.path.exists(PID_FILE):
            os.remove(PID_FILE)
        log_request('[SHUTDOWN] Proxy server stopped')

        # 关闭日志处理器
        for logger in [request_logger, error_logger, access_logger]:
            if logger and logger.handler:
                logger.handler.close()


if __name__ == '__main__':
    sys.exit(main())
