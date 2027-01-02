"""用途：扫描项目代码，生成 AI 可读索引与校验报告，供后续维护使用。"""
from __future__ import annotations

import ast
import json
import re
import subprocess
import sys
from dataclasses import dataclass, asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

ROOT: Path = Path(__file__).resolve().parent.parent
BACKEND: Path = ROOT / 'backend'
FRONTEND: Path = ROOT / 'frontend'
DOCS: Path = ROOT / 'docs'
AI_DIR: Path = DOCS / 'ai'
WIKI_DIR: Path = DOCS / 'wiki'

MODULE_META: Dict[str, Dict[str, Any]] = {
    'backend': {'title': '应用入口与蓝图注册', 'keywords': ['Flask', 'Waitress', '启动流程'], 'wiki': ['docs/wiki/01-启动与架构.md']},
    'backend/album': {'title': '相册、人脸识别与用户分类', 'keywords': ['相册', '人脸', '人物聚类', '收藏'], 'wiki': ['docs/wiki/05-相册与人脸识别.md']},
    'backend/auth': {'title': '登录认证与请求鉴权', 'keywords': ['Token', '登录', '权限'], 'wiki': ['docs/wiki/01-启动与架构.md']},
    'backend/common': {'title': '通用基础设施', 'keywords': ['异常捕获', '日志', '线程池', '进度', 'i18n'], 'wiki': ['docs/wiki/01-启动与架构.md', 'docs/wiki/08-i18n与校验.md']},
    'backend/db': {'title': 'SQLite 持久化与版本迁移', 'keywords': ['SQLite', 'DB_VERSION', '迁移', '索引'], 'wiki': ['docs/wiki/02-数据库与迁移.md']},
    'backend/file_name_repository': {'title': '文件名库与批量检测', 'keywords': ['待录入', '已录入', '批量检测'], 'wiki': ['docs/wiki/03-文件索引与扫描生命周期.md']},
    'backend/file_repository': {'title': '文件仓库、扫描、查重与回收站', 'keywords': ['扫描', '查重', '忽略清单', '回收站'], 'wiki': ['docs/wiki/03-文件索引与扫描生命周期.md', 'docs/wiki/04-查重与忽略清单.md']},
    'backend/i18n': {'title': '后端多语言资源', 'keywords': ['zh.py', 'en.py', 'key 对齐'], 'wiki': ['docs/wiki/08-i18n与校验.md']},
    'backend/model': {'title': 'API 返回数据类', 'keywords': ['Result', 'dataclass'], 'wiki': ['docs/wiki/01-启动与架构.md']},
    'backend/organize': {'title': '文件整理模块', 'keywords': ['整理记录', '重命名脚本', '目录结构', '空目录清理'], 'wiki': ['docs/wiki/13-文件整理与目录保留.md']},
    'backend/repository': {'title': '多仓库元数据管理', 'keywords': ['仓库', '默认仓库'], 'wiki': ['docs/wiki/02-数据库与迁移.md']},
    'backend/setting': {'title': '系统设置与业务配置', 'keywords': ['setting.json', '配置回调'], 'wiki': ['docs/wiki/01-启动与架构.md']},
    'backend/system': {'title': '版本、更新日志与系统维护', 'keywords': ['版本', '更新日志', '日志清理'], 'wiki': ['docs/wiki/10-版本变更记录.md']},
    'backend/task_center': {'title': '异步任务中心', 'keywords': ['任务状态', '轮询', '停止'], 'wiki': ['docs/wiki/06-任务中心与异步任务.md']},
    'backend/user': {'title': '全局用户与仓库权限', 'keywords': ['用户管理', '登录历史', '权限'], 'wiki': ['docs/wiki/01-启动与架构.md']},
    'frontend': {'title': '前端应用入口与通用资源', 'keywords': ['原生 JS', '静态资源'], 'wiki': ['docs/wiki/07-前端页面与组件约定.md']},
    'frontend/album': {'title': '相册浏览与设置页面', 'keywords': ['相册', '人物', '照片分类'], 'wiki': ['docs/wiki/05-相册与人脸识别.md']},
    'frontend/common': {'title': '前端公共库与 UI 组件', 'keywords': ['Request', 'Toast', 'UIComponents', 'i18n'], 'wiki': ['docs/wiki/07-前端页面与组件约定.md']},
    'frontend/file_name_repository': {'title': '文件名库页面', 'keywords': ['待录入', '已录入', '批量录入'], 'wiki': ['docs/wiki/03-文件索引与扫描生命周期.md']},
    'frontend/file_repository': {'title': '文件仓库、查重与回收站页面', 'keywords': ['查重', '忽略清单', '回收站'], 'wiki': ['docs/wiki/04-查重与忽略清单.md']},
    'frontend/home': {'title': '首页与仓库切换', 'keywords': ['统计', '更新日志'], 'wiki': ['docs/wiki/01-启动与架构.md']},
    'frontend/login': {'title': '登录页面', 'keywords': ['登录', 'Token'], 'wiki': ['docs/wiki/01-启动与架构.md']},
    'frontend/organize': {'title': '整理任务与记录页面', 'keywords': ['整理', '整理后位置'], 'wiki': ['docs/wiki/13-文件整理与目录保留.md']},
    'frontend/setting': {'title': '系统设置页面', 'keywords': ['用户管理', '查重设置'], 'wiki': ['docs/wiki/04-查重与忽略清单.md']},
    'frontend/system': {'title': '系统日志页面', 'keywords': ['日志'], 'wiki': ['docs/wiki/09-运维部署与故障排查.md']},
    'frontend/video_player': {'title': '视频播放页面', 'keywords': ['ArtPlayer', '流媒体'], 'wiki': ['docs/wiki/07-前端页面与组件约定.md']},
    'root': {'title': '项目根目录配置与部署', 'keywords': ['Docker', 'requirements', '启动脚本'], 'wiki': ['docs/wiki/09-运维部署与故障排查.md']},
}

BACKEND_ROLE_RULES: Tuple[Tuple[str, str], ...] = (
    ('_routes.py', 'route'),
    ('_processor.py', 'processor'),
    ('_service.py', 'service'),
    ('_manager.py', 'manager'),
    ('_constants.py', 'constant'),
    ('_utils.py', 'util'),
    ('_helper.py', 'helper'),
    ('_models.py', 'model'),
)


@dataclass
class Issue:
    """用途：描述索引生成或校验过程中发现的问题。"""
    level: str
    code: str
    detail: str


def read_text(path: Path) -> str:
    """用途：以 UTF-8 读取文本，兼容历史文件中的编码差异。"""
    return path.read_text(encoding='utf-8', errors='replace')


def git_short_commit() -> str:
    """用途：读取当前 HEAD 短提交号，作为索引的校验基准。"""
    try:
        result: subprocess.CompletedProcess[str] = subprocess.run(
            ['git', '-C', str(ROOT), 'rev-parse', '--short', 'HEAD'],
            capture_output=True, text=True, check=True,
        )
        return result.stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return 'unknown'


def baseline_commit() -> str:
    """用途：读取 docs/BASELINE 中记录的文档基准提交，保证索引可重复生成。"""
    path: Path = DOCS / 'BASELINE'
    if path.exists():
        value: str = read_text(path).strip()
        if value:
            return value
    return git_short_commit()


def module_id_of(path: Path) -> str:
    """用途：把文件归入模块，模块粒度为 backend/frontend 下的一级目录。"""
    parts: List[str] = path.relative_to(ROOT).parts
    if parts[0] in ('backend', 'frontend') and len(parts) >= 2:
        if parts[0] == 'backend' and parts[1].endswith('.py'):
            return 'backend'
        if parts[0] == 'frontend' and parts[1].endswith(('.js', '.html', '.css')):
            return 'frontend'
        return f'{parts[0]}/{parts[1]}'
    return 'root'


def role_of(path: Path) -> str:
    """用途：根据文件名与目录推断文件在项目中的角色。"""
    name: str = path.name
    if path.parts[-2:-1] == ('model',):
        return 'model'
    if 'i18n' in name or 'i18n' in path.parts:
        return 'i18n'
    if name == 'main.py' or name == 'run.py':
        return 'app-entry'
    for suffix, role in BACKEND_ROLE_RULES:
        if name.endswith(suffix):
            return role
    if name.endswith('_request.js'):
        return 'api-client'
    if path.suffix == '.html':
        return 'page'
    if path.suffix == '.css':
        return 'style'
    if 'common' in path.parts:
        return 'shared'
    return 'service' if path.suffix == '.py' else 'page-script'


def parse_table_constants() -> Dict[str, str]:
    """用途：从 db_constants.py 解析常量类名到真实表名的映射。"""
    mapping: Dict[str, str] = {}
    path: Path = BACKEND / 'db' / 'db_constants.py'
    if not path.exists():
        return mapping
    tree: ast.AST = ast.parse(read_text(path))
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        for stmt in node.body:
            if not isinstance(stmt, ast.Assign):
                continue
            for target in stmt.targets:
                if not isinstance(target, ast.Name):
                    continue
                if target.id not in ('TABLE_NAME', 'TABLE_FILES', 'TABLE_GROUPS'):
                    continue
                if isinstance(stmt.value, ast.Constant) and isinstance(stmt.value.value, str):
                    mapping[node.name] = stmt.value.value
    return mapping


def parse_blueprint_prefixes() -> Dict[str, str]:
    """用途：从 main.py 解析蓝图变量名到 URL 前缀的映射。"""
    prefixes: Dict[str, str] = {}
    path: Path = BACKEND / 'main.py'
    if not path.exists():
        return prefixes
    tree: ast.AST = ast.parse(read_text(path))
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func: ast.expr = node.func
        if not isinstance(func, ast.Attribute) or func.attr != 'register_blueprint':
            continue
        if not node.args or not isinstance(node.args[0], ast.Name):
            continue
        name: str = node.args[0].id
        for kw in node.keywords:
            if kw.arg == 'url_prefix' and isinstance(kw.value, ast.Constant) and isinstance(kw.value.value, str):
                prefixes[name] = kw.value.value
    return prefixes


def str_arg(call: ast.Call, index: int = 0) -> Optional[str]:
    """用途：读取调用表达式中的字符串位置参数。"""
    if len(call.args) <= index:
        return None
    arg: ast.expr = call.args[index]
    return arg.value if isinstance(arg, ast.Constant) and isinstance(arg.value, str) else None


def parse_routes(path: Path, prefixes: Dict[str, str]) -> List[Dict[str, Any]]:
    """用途：提取一个 Python 文件中的 Flask 路由信息。"""
    routes: List[Dict[str, Any]] = []
    try:
        tree: ast.AST = ast.parse(read_text(path))
    except SyntaxError:
        return routes
    for node in ast.walk(tree):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for deco in node.decorator_list:
            if not isinstance(deco, ast.Call) or not isinstance(deco.func, ast.Attribute):
                continue
            if deco.func.attr != 'route':
                continue
            rule: Optional[str] = str_arg(deco)
            if rule is None:
                continue
            bp_name: Optional[str] = deco.func.value.id if isinstance(deco.func.value, ast.Name) else None
            prefix: str = prefixes.get(bp_name or '', '')
            full_path: str = (prefix.rstrip('/') + '/' + rule.lstrip('/')) if prefix else rule
            methods: List[str] = []
            for kw in deco.keywords:
                if kw.arg == 'methods' and isinstance(kw.value, (ast.List, ast.Tuple)):
                    methods = [e.value for e in kw.value.elts if isinstance(e, ast.Constant) and isinstance(e.value, str)]
            if not methods:
                methods = ['GET']
            has_token: bool = any(
                (isinstance(d, ast.Name) and d.id == 'token_required') or
                (isinstance(d, ast.Attribute) and d.attr == 'token_required')
                for d in node.decorator_list
            )
            routes.append({
                'path': full_path,
                'methods': sorted(methods),
                'rule': rule,
                'blueprint': bp_name,
                'auth_decorator': has_token,
                'handler': node.name,
                'line': node.lineno,
            })
    return routes


def parse_symbols(path: Path) -> List[str]:
    """用途：提取 Python 文件顶层类与函数名，作为文件级索引。"""
    symbols: List[str] = []
    try:
        tree: ast.AST = ast.parse(read_text(path))
    except SyntaxError:
        return symbols
    for node in tree.body:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(f'{node.name}:{node.lineno}')
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id.isupper():
                    symbols.append(f'{target.id}:{node.lineno}')
    return symbols


def parse_js_objects(text: str) -> List[str]:
    """用途：提取前端 JS 顶层对象名（State、UIController、App 等）。"""
    return re.findall(r'^const\s+([A-Za-z_$][\w$]*)\s*=\s*\{', text, flags=re.MULTILINE)


def parse_js_urls(text: str) -> List[str]:
    """用途：提取前端 Request 调用中的接口地址。"""
    return sorted(set(re.findall(r'Request\.(?:get|post|put|delete)\(\s*[\'"]([^\'"]+)', text)))


def parse_python_i18n(path: Path) -> Set[str]:
    """用途：解析后端 TRANSLATIONS 字典的 key 集合。"""
    if not path.exists():
        return set()
    try:
        value: Any = ast.literal_eval(read_text(path).split('=', 1)[1].strip())
    except (SyntaxError, ValueError, IndexError):
        return set()
    return set(value.keys()) if isinstance(value, dict) else set()


def parse_js_i18n(path: Path) -> Set[str]:
    """用途：按嵌套层级解析前端语言包的点分 key 集合。"""
    if not path.exists():
        return set()
    keys: Set[str] = set()
    stack: List[str] = []
    for line in read_text(path).splitlines():
        plain: str = re.sub(r'"(?:\\.|[^"\\])*"', '""', line)
        matches: List[str] = re.findall(r'"([\w]+)"\s*:', line)
        for key in matches:
            keys.add('.'.join(stack + [key]))
        opens: int = plain.count('{')
        closes: int = plain.count('}')
        if opens and matches:
            stack.extend([matches[-1]] * opens)
        if closes:
            stack = stack[:-closes] if closes <= len(stack) else []
    return keys


def build_file_index(table_map: Dict[str, str], prefixes: Dict[str, str]) -> Tuple[List[Dict[str, Any]], List[Dict[str, Any]]]:
    """用途：构建文件级索引并收集所有路由条目。"""
    files: List[Dict[str, Any]] = []
    all_routes: List[Dict[str, Any]] = []
    paths: List[Path] = sorted(
        [p for p in BACKEND.rglob('*.py') if '__pycache__' not in p.parts],
        key=lambda p: p.as_posix(),
    )
    paths += sorted(
        [p for p in FRONTEND.rglob('*.js') if '__pycache__' not in p.parts],
        key=lambda p: p.as_posix(),
    )
    paths += sorted(FRONTEND.rglob('*.html'), key=lambda p: p.as_posix())
    paths += sorted(FRONTEND.rglob('*.css'), key=lambda p: p.as_posix())
    for path in paths:
        rel: str = path.relative_to(ROOT).as_posix()
        text: str = read_text(path)
        entry: Dict[str, Any] = {
            'path': rel,
            'module': module_id_of(path),
            'role': role_of(path),
            'lines': len(text.splitlines()),
            'symbols': [],
            'routes': [],
            'api_urls': [],
            'tables': [],
        }
        if path.suffix == '.py':
            entry['symbols'] = parse_symbols(path)
            entry['routes'] = parse_routes(path, prefixes)
            for route in entry['routes']:
                route['file'] = rel
            all_routes.extend(entry['routes'])
            for cls, table in table_map.items():
                if f'DBConstants.{cls}.TABLE_' in text and table not in entry['tables']:
                    entry['tables'].append(table)
        elif path.suffix == '.js':
            entry['symbols'] = parse_js_objects(text)
            entry['api_urls'] = parse_js_urls(text)
        files.append(entry)
    return files, all_routes


def build_project_map(files: List[Dict[str, Any]], commit: str, counts: Dict[str, int]) -> Dict[str, Any]:
    """用途：按模块聚合文件索引，生成模块级导航。"""
    grouped: Dict[str, List[Dict[str, Any]]] = {}
    for item in files:
        grouped.setdefault(item['module'], []).append(item)
    modules: List[Dict[str, Any]] = []
    for module_id in sorted(grouped):
        meta: Dict[str, Any] = MODULE_META.get(module_id, {'title': module_id, 'keywords': [], 'wiki': []})
        items: List[Dict[str, Any]] = grouped[module_id]
        modules.append({
            'id': module_id,
            'title': meta['title'],
            'keywords': meta['keywords'],
            'wiki': meta['wiki'],
            'file_count': len(items),
            'route_count': sum(len(f['routes']) for f in items),
            'entry_files': [f['path'] for f in items if f['role'] in ('app-entry', 'route', 'page')][:12],
            'source_files': [f['path'] for f in items],
        })
    return {
        'schema_version': 1,
        'verified_commit': commit,
        'counts': counts,
        'modules': modules,
    }


def render_routes(routes: List[Dict[str, Any]], commit: str) -> str:
    """用途：把路由列表渲染为 Markdown 表格。"""
    lines: List[str] = [
        '# API 路由清单',
        '',
        f'> 由 `tools/gen_docs_index.py` 自动生成，基准提交 `{commit}`。请勿手工编辑。',
        '',
        f'共 {len(routes)} 个路由。',
        '',
        '| 方法 | 路径 | 处理函数 | Token 装饰器 | 源文件 |',
        '| --- | --- | --- | --- | --- |',
    ]
    for route in sorted(routes, key=lambda r: (r['path'], r['methods'][0])):
        source: str = f"{route['file']}:{route['line']}"
        lines.append(
            f"| {'/'.join(route['methods'])} | `{route['path']}` | `{route['handler']}` | "
            f"{'是' if route['auth_decorator'] else '否'} | {source} |"
        )
    lines.append('')
    return '\n'.join(lines)


def front_matter_stale(commit: str) -> List[str]:
    """用途：按 wiki 页 front-matter 中的 source_files 检查代码是否发生变更。"""
    stale: List[str] = []
    for path in sorted(WIKI_DIR.glob('*.md')):
        text: str = read_text(path)
        match: Optional[re.Match[str]] = re.search(r'^verified_commit:\s*(\S+)', text, flags=re.MULTILINE)
        if not match:
            stale.append(f'{path.name}: 缺少 verified_commit')
            continue
        base: str = match.group(1)
        if base == commit or base == 'unknown' or commit == 'unknown':
            continue
        sources: List[str] = re.findall(r'^\s+-\s+((?:backend/|frontend/|config\.py|requirements\.txt)\S*)', text, flags=re.MULTILINE)
        if not sources:
            continue
        try:
            result: subprocess.CompletedProcess[str] = subprocess.run(
                ['git', '-C', str(ROOT), 'diff', '--name-only', base, 'HEAD', '--', *sources],
                capture_output=True, text=True, check=True,
            )
        except (OSError, subprocess.CalledProcessError):
            continue
        if result.stdout.strip():
            stale.append(f'{path.name}: 基准 {base} 之后有源码变更')
    return stale


def check_issues(files: List[Dict[str, Any]], issues: List[Issue]) -> Dict[str, int]:
    """用途：执行结构校验并统计关键数量。"""
    backend_zh: Set[str] = parse_python_i18n(BACKEND / 'i18n' / 'zh.py')
    backend_en: Set[str] = parse_python_i18n(BACKEND / 'i18n' / 'en.py')
    frontend_zh: Set[str] = parse_js_i18n(FRONTEND / 'common' / 'i18n' / 'zh.js')
    frontend_en: Set[str] = parse_js_i18n(FRONTEND / 'common' / 'i18n' / 'en.js')
    if backend_zh != backend_en:
        issues.append(Issue('ERROR', 'i18n-backend', f'后端 key 不一致: 仅中文 {sorted(backend_zh - backend_en)[:5]}, 仅英文 {sorted(backend_en - backend_zh)[:5]}'))
    if frontend_zh != frontend_en:
        issues.append(Issue('ERROR', 'i18n-frontend', f'前端 key 不一致: 仅中文 {sorted(frontend_zh - frontend_en)[:5]}, 仅英文 {sorted(frontend_en - frontend_zh)[:5]}'))
    for path in sorted(FRONTEND.rglob('*.html')):
        stem: str = path.name[:-5]
        for suffix in ('.js', '.css'):
            if not (path.parent / f'{stem}{suffix}').exists():
                issues.append(Issue('ERROR', 'html-pair', f'{path.relative_to(ROOT).as_posix()} 缺少同名 {suffix}'))
    constants: str = read_text(BACKEND / 'db' / 'db_constants.py')
    version_match: Optional[re.Match[str]] = re.search(r'DB_VERSION:\s*int\s*=\s*(\d+)', constants)
    if version_match:
        version: int = int(version_match.group(1))
        manager: str = read_text(BACKEND / 'db' / 'db_manager.py')
        if f'old_version < {version}' not in manager:
            issues.append(Issue('ERROR', 'db-migration', f'DB_VERSION={version} 但 db_manager.py 缺少对应迁移分支'))
    else:
        version = 0
        issues.append(Issue('ERROR', 'db-version', '未能解析 DB_VERSION'))
    route_count: int = sum(len(f['routes']) for f in files)
    if route_count == 0:
        issues.append(Issue('ERROR', 'routes', '未扫描到任何 Flask 路由'))
    return {
        'backend_py': sum(1 for f in files if f['path'].startswith('backend/') and f['path'].endswith('.py')),
        'frontend_js': sum(1 for f in files if f['path'].endswith('.js')),
        'frontend_html': sum(1 for f in files if f['path'].endswith('.html')),
        'frontend_css': sum(1 for f in files if f['path'].endswith('.css')),
        'api_routes': route_count,
        'backend_i18n_keys': len(backend_zh),
        'frontend_i18n_keys': len(frontend_zh),
        'db_version': version,
    }


def render_report(counts: Dict[str, int], issues: List[Issue], commit: str) -> str:
    """用途：渲染校验报告，区分错误与提醒。"""
    lines: List[str] = [
        '# 索引校验报告',
        '',
        f'> 基准提交 `{commit}`，由 `tools/gen_docs_index.py --check` 更新。',
        '',
        '| 指标 | 数值 |',
        '| --- | --- |',
    ]
    for key, value in counts.items():
        lines.append(f'| {key} | {value} |')
    lines += ['', '## 问题', '']
    if issues:
        lines += ['| 级别 | 代码 | 说明 |', '| --- | --- | --- |']
        for issue in issues:
            lines.append(f'| {issue.level} | `{issue.code}` | {issue.detail} |')
    else:
        lines.append('无。')
    lines.append('')
    return '\n'.join(lines)


def main() -> int:
    """用途：命令行入口，生成索引或执行一致性校验。"""
    check_mode: bool = '--check' in sys.argv[1:]
    commit: str = baseline_commit()
    issues: List[Issue] = []
    table_map: Dict[str, str] = parse_table_constants()
    prefixes: Dict[str, str] = parse_blueprint_prefixes()
    files, routes = build_file_index(table_map, prefixes)
    counts: Dict[str, int] = check_issues(files, issues)
    for item in front_matter_stale(commit):
        issues.append(Issue('WARN', 'wiki-stale', item))
    payloads: Dict[Path, str] = {
        AI_DIR / 'project-map.json': json.dumps(build_project_map(files, commit, counts), ensure_ascii=False, indent=2) + '\n',
        AI_DIR / 'file-index.json': json.dumps({
            'schema_version': 1,
            'verified_commit': commit,
                'files': files,
        }, ensure_ascii=False, indent=2) + '\n',
        AI_DIR / 'api-routes.md': render_routes(routes, commit),
        AI_DIR / 'check-report.md': render_report(counts, issues, commit),
    }
    if check_mode:
        drift: List[str] = []
        for path, content in payloads.items():
            if not path.exists() or read_text(path) != content:
                drift.append(path.relative_to(ROOT).as_posix())
        if drift:
            issues.append(Issue('ERROR', 'index-drift', '索引与代码不一致: ' + ', '.join(drift)))
        for issue in issues:
            sys.stdout.write(f'[{issue.level}] {issue.code}: {issue.detail}\n')
        return 1 if any(i.level == 'ERROR' for i in issues) else 0
    AI_DIR.mkdir(parents=True, exist_ok=True)
    for path, content in payloads.items():
        path.write_text(content, encoding='utf-8')
        sys.stdout.write(f'已生成 {path.relative_to(ROOT).as_posix()}\n')
    for issue in issues:
        sys.stdout.write(f'[{issue.level}] {issue.code}: {issue.detail}\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
