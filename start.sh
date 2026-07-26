#!/bin/bash
#
# Claude Proxy 启动脚本
# 使用 nohup 方式启动，避免 Python 3 fork 问题
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

PID_FILE="$SCRIPT_DIR/proxy.pid"
LOG_FILE="$SCRIPT_DIR/proxy-daemon.log"

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

echo_info() {
    echo -e "${GREEN}[INFO]${NC} $1"
}

echo_warn() {
    echo -e "${YELLOW}[WARN]${NC} $1"
}

echo_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 检测 Python
find_python() {
    if command -v python3 &> /dev/null; then
        PYTHON_CMD="python3"
    elif command -v python &> /dev/null; then
        PYTHON_CMD="python"
    else
        echo_error "Python not found. Please install Python 2.7+ or 3.x"
        exit 1
    fi

    # 检查版本
    VERSION=$($PYTHON_CMD --version 2>&1 | awk '{print $2}')
    echo_info "Using Python: $PYTHON_CMD (version: $VERSION)"
}

# 检查配置文件
check_config() {
    if [ ! -f "config.json" ]; then
        echo_warn "Config file not found, creating default..."
        $PYTHON_CMD proxy.py --init-config
    fi
}

# 创建日志目录
setup_logs() {
    LOG_DIR="$SCRIPT_DIR/logs"
    if [ ! -d "$LOG_DIR" ]; then
        mkdir -p "$LOG_DIR"
        echo_info "Created logs directory: $LOG_DIR"
    fi
}

# 获取 PID
get_pid() {
    if [ -f "$PID_FILE" ]; then
        cat "$PID_FILE"
    else
        echo ""
    fi
}

# 检查进程是否运行
is_running() {
    local pid=$1
    if [ -n "$pid" ] && kill -0 "$pid" 2>/dev/null; then
        return 0
    fi
    return 1
}

# 主函数
main() {
    echo ""
    echo "╔═══════════════════════════════════════════════════════════╗"
    echo "║           Claude Code 429 Retry Proxy                     ║"
    echo "╚═══════════════════════════════════════════════════════════╝"
    echo ""

    find_python
    check_config
    setup_logs

    # 检查参数
    case "${1:-}" in
        start)
            echo_info "Starting proxy server..."

            # 检查是否已经在运行
            EXISTING_PID=$(get_pid)
            if is_running "$EXISTING_PID"; then
                echo_error "Proxy server is already running (PID: $EXISTING_PID)"
                exit 1
            fi

            # 使用 nohup 启动
            nohup $PYTHON_CMD proxy.py > "$LOG_FILE" 2>&1 &
            NEW_PID=$!
            echo $NEW_PID > "$PID_FILE"

            sleep 2

            if is_running "$NEW_PID"; then
                echo_info "Proxy server started successfully (PID: $NEW_PID)"
                echo_info "Logs: $LOG_FILE"
            else
                echo_error "Failed to start proxy server"
                echo_error "Check logs: $LOG_FILE"
                exit 1
            fi
            ;;

        stop)
            echo_info "Stopping proxy server..."

            PID=$(get_pid)
            if is_running "$PID"; then
                kill "$PID" 2>/dev/null || true

                # 等待进程结束
                for i in {1..10}; do
                    sleep 0.5
                    if ! is_running "$PID"; then
                        break
                    fi
                done

                # 如果还在运行，强制杀死
                if is_running "$PID"; then
                    kill -9 "$PID" 2>/dev/null || true
                fi

                rm -f "$PID_FILE"
                echo_info "Proxy server stopped (PID: $PID)"
            else
                echo_info "Proxy server is not running"
                rm -f "$PID_FILE"
            fi
            ;;

        restart)
            echo_info "Restarting proxy server..."
            $0 stop
            sleep 1
            $0 start
            ;;

        status)
            PID=$(get_pid)
            if is_running "$PID"; then
                echo_info "Proxy server is running (PID: $PID)"
                echo ""

                # 尝试获取统计信息
                $PYTHON_CMD -c "
import urllib.request
import json
try:
    resp = urllib.request.urlopen('http://127.0.0.1:9090/stats', timeout=3)
    stats = json.loads(resp.read().decode('utf-8'))
    print('Statistics:')
    print('  Total Requests:    %d' % stats['total_requests'])
    print('  Total Responses:   %d' % stats['total_responses'])
    print('  Total Errors:      %d' % stats['total_errors'])
    print('  Total Retries:     %d' % stats['total_retries'])
    print('  Success Rate:      %.2f%%' % stats['success_rate'])
    print('  Avg Response Time: %.2fms' % stats['avg_response_time_ms'])
    print('  Uptime:            %ds' % stats['uptime_seconds'])
except Exception as e:
    print('Failed to get stats:', e)
" 2>/dev/null || echo "Note: Metrics server not responding"
            else
                echo_info "Proxy server is not running"
                rm -f "$PID_FILE"
            fi
            ;;

        logs)
            # 查看日志
            tail -f "$LOG_FILE"
            ;;

        *)
            echo "Usage: $0 {start|stop|restart|status|logs}"
            echo ""
            echo "Commands:"
            echo "  start   - Start proxy server"
            echo "  stop    - Stop proxy server"
            echo "  restart - Restart proxy server"
            echo "  status  - Show proxy status"
            echo "  logs    - View proxy logs (tail -f)"
            echo ""
            echo "Or run directly:"
            echo "  $PYTHON_CMD proxy.py              # Foreground"
            echo "  $PYTHON_CMD proxy.py --help       # Help"
            ;;
    esac
}

main "$@"
