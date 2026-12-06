#!/bin/bash

# Creative AI Studio - 初期セットアップスクリプト
# このスクリプトはプロジェクトの初期化に必要な全てのステップを実行します

set -euo pipefail

echo "🚀 Creative AI Studio セットアップを開始します..."
echo ""

# カラー定義
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# ステップカウンター
STEP=1
CURRENT_PHASE="初期化"

print_failure_context() {
    local failed_command="$1"

    printf '\n❌ セットアップに失敗しました\n' >&2
    printf '   フェーズ: %s\n' "$CURRENT_PHASE" >&2
    printf '   失敗したコマンド: %s\n' "$failed_command" >&2
}

on_error() {
    local exit_code="$1"
    local failed_command="${2%%$'\n'*}"

    trap - ERR
    print_failure_context "$failed_command"
    exit "$exit_code"
}

fail_setup() {
    local message="$1"
    local failed_command="$2"

    printf '❌ %s\n' "$message" >&2
    print_failure_context "$failed_command"
    exit 1
}

trap 'on_error "$?" "$BASH_COMMAND"' ERR

print_step() {
    CURRENT_PHASE="$1"
    echo -e "${BLUE}[ステップ $STEP]${NC} $1"
    STEP=$((STEP + 1))
}

# 依存パッケージのインストールなど出力が多いコマンドを静かに実行する。
# 成功時は何も表示せず、失敗時はフェーズ・コマンド・ログ末尾・次の手順を表示して終了する。
run_quiet() {
    local hint="$1"
    shift
    local log_file
    log_file="$(mktemp "${TMPDIR:-/tmp}/creative-ai-setup.XXXXXX")"
    local exit_code=0
    "$@" > "$log_file" 2>&1 || exit_code=$?
    if [ "$exit_code" -ne 0 ]; then
        trap - ERR
        printf '\n--- %s の出力（末尾 40 行）---\n' "$*" >&2
        tail -n 40 "$log_file" >&2
        printf -- '--- ここまで（全文: %s）---\n' "$log_file" >&2
        print_failure_context "$*"
        printf '   終了コード: %s\n' "$exit_code" >&2
        printf '   次の手順: %s\n' "$hint" >&2
        exit "$exit_code"
    fi
    rm -f "$log_file"
}

print_success() {
    echo -e "${GREEN}✓${NC} $1"
}

print_warning() {
    echo -e "${YELLOW}⚠${NC} $1"
}

# ステップ 1: 前提条件確認
print_step "前提条件を確認しています..."

# バージョン方針（推奨: .python-version / .nvmrc、最低バージョン）は
# scripts/check_local_setup.py だけが持つ。ここでは venv 作成前なので
# システムの python3 で --toolchain-only を実行して判定を委ねる。
SETUP_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
TOOLCHAIN_CHECK="${SETUP_ROOT}/scripts/check_local_setup.py"

if ! command -v python3 &> /dev/null; then
    fail_setup "Python 3 が見つかりません（対応バージョンは .python-version と scripts/check_local_setup.py を参照）" "command -v python3"
fi
if ! PYTHON_VERSION=$(python3 --version); then
    fail_setup "Python 3 のバージョンを取得できません" "python3 --version"
fi

if ! command -v node &> /dev/null; then
    fail_setup "Node.js が見つかりません（対応バージョンは .nvmrc と scripts/check_local_setup.py を参照）" "command -v node"
fi
if ! NODE_VERSION=$(node --version); then
    fail_setup "Node.js のバージョンを取得できません" "node --version"
fi

if ! TOOLCHAIN_REPORT=$(python3 "$TOOLCHAIN_CHECK" --toolchain-only \
        --python-version "$PYTHON_VERSION" --node-version "$NODE_VERSION" 2>&1); then
    printf '%s\n' "$TOOLCHAIN_REPORT" >&2
    fail_setup "Python / Node.js のバージョンが対応範囲外です（検出: ${PYTHON_VERSION} / Node.js ${NODE_VERSION}）" "toolchain version check"
fi
printf '%s\n' "$TOOLCHAIN_REPORT"
if [[ "$TOOLCHAIN_REPORT" == *"[WARN]"* ]]; then
    print_warning "推奨バージョン以外で続行します（推奨: .python-version / .nvmrc）"
fi
print_success "Python 3 は インストール済み (${PYTHON_VERSION})"
print_success "Node.js はインストール済み (${NODE_VERSION})"

echo ""

# ステップ 2: Python 環境構築
print_step "Python 仮想環境を構築しています..."

if [ ! -d "venv" ]; then
    python3 -m venv venv
    print_success "仮想環境を作成しました"
else
    print_warning "仮想環境 (venv) は既に存在します"
fi

# 仮想環境をアクティベート
source venv/bin/activate
print_success "仮想環境をアクティベートしました"

echo ""

# ステップ 3: Python パッケージインストール
print_step "Python パッケージをインストールしています..."

run_quiet "ネットワーク接続を確認し、venv を有効にして pip install --upgrade pip setuptools wheel を再実行してください" \
    pip install --upgrade pip setuptools wheel
print_success "pip をアップグレードしました"

run_quiet "上のエラーで失敗したパッケージを確認してください。Python のバージョンが対応範囲か（python3 scripts/check_local_setup.py --toolchain-only）、ビルドに必要なツール（コンパイラなど）が入っているかを確認し、venv を有効にして pip install -r requirements.txt を再実行してください" \
    pip install -r requirements.txt
print_success "requirements.txt からパッケージをインストールしました"

echo ""

# ステップ 4: ディレクトリ構造を作成
print_step "必要なディレクトリを作成しています..."

mkdir -p outputs/images
print_success "outputs/images を作成しました"

mkdir -p outputs/audio
print_success "outputs/audio を作成しました"

mkdir -p outputs/videos
print_success "outputs/videos を作成しました"

mkdir -p outputs/models3d
print_success "outputs/models3d を作成しました"

mkdir -p data
print_success "data ディレクトリを作成しました"

mkdir -p data/projects data/feedback
print_success "project / feedback データディレクトリを作成しました"

echo ""

# ステップ 5: データベース初期化
print_step "データベースを初期化しています..."

python3 << 'EOF'
from pathlib import Path
from core.storage.repositories.job_repository import JobRepository

db_path = Path("data/jobs.db")
repo = JobRepository(str(db_path))
print(f"✓ ジョブリポジトリを初期化しました: {db_path}")
EOF

print_success "データベースと初期テーブルをセットアップしました"

echo ""

# ステップ 6: Web UI セットアップ
print_step "Web UI パッケージをインストールしています..."

cd apps/web
run_quiet "Node.js のバージョンを確認し、apps/web で npm ci を再実行してください。package-lock.json と package.json が食い違う場合は npm install でロックを更新してください" \
    npm ci
print_success "Web UI のロック済み依存パッケージをインストールしました"

cd - > /dev/null

echo ""

# ステップ 7: 環境設定ファイル作成
print_step "環境設定ファイルを作成しています..."

if [ ! -f ".env" ]; then
    cat > .env << 'EOF'
# Creative AI Studio 環境設定

# API
API_HOST=127.0.0.1
API_PORT=8000
WEB_PORT=5173
API_RELOAD=true

# Database
DB_PATH=./data/jobs.db

# Models
MODELS_ROOT=./models
MODELS_MANIFEST_ROOT=./models/manifests

# Output
OUTPUT_DIR=./outputs
OUTPUT_IMAGE_DIR=./outputs/images
OUTPUT_AUDIO_DIR=./outputs/audio
OUTPUT_VIDEO_DIR=./outputs/videos

# Local asset catalogs
LORA_ROOT=./models/loras

# Optional semantic judge
QUALITY_ENABLE_SEMANTIC_JUDGE=false
QUALITY_SEMANTIC_LOCAL_ONLY=true
QUALITY_SEMANTIC_IMAGE_MODEL=openai/clip-vit-base-patch32
QUALITY_SEMANTIC_AUDIO_MODEL=laion/clap-htsat-unfused

# Logging
LOG_LEVEL=INFO

# Runtime
MAX_CACHED_MODELS=1
EOF
    print_success ".env ファイルを作成しました"
else
    print_warning ".env ファイルは既に存在します"
fi

if [ ! -f "apps/web/.env" ]; then
    cp apps/web/.env.example apps/web/.env
    print_success "apps/web/.env ファイルを作成しました"
else
    print_warning "apps/web/.env ファイルは既に存在します"
fi

echo ""

# ステップ 8: 初期化完了
echo -e "${GREEN}================================================================${NC}"
echo -e "${GREEN}✓ セットアップが完了しました！${NC}"
echo -e "${GREEN}================================================================${NC}"
echo ""

echo "📋 次のステップ:"
echo ""
echo "1️⃣  Studio をまとめて起動する:"
echo "   ./scripts/start_studio.sh"
echo ""
echo "2️⃣  API サーバーを個別に起動する:"
echo "   ./scripts/run_api_dev.sh"
echo ""
echo "3️⃣  Web UI を個別に起動する:"
echo "   cd apps/web && npm run dev"
echo ""
echo "4️⃣  API Docs を確認:"
echo "   http://localhost:8000/docs"
echo ""
echo "5️⃣  Web UI を表示:"
echo "   http://localhost:5173"
echo ""
echo "📚 詳細は README.md を参照してください"
echo ""
