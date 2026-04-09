from pathlib import Path
import json
import re
from collections import Counter, deque
from typing import Optional

from fastapi import FastAPI, File, Request, UploadFile
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

BASE = Path(__file__).resolve().parent.parent
WORKSPACE = BASE.parent.parent
DATA_FILE = BASE / 'data' / 'sample-packages.json'
STATE_FILE = BASE / 'data' / 'graph-state.json'
DEFAULT_SOURCE = 'debian'
DEFAULT_GRAPH_LIMIT = 1200
REPO_ROOTS = {
    'debian': WORKSPACE / 'debian-repo',
    'ubuntu': WORKSPACE / 'ubuntu-repo',
}

app = FastAPI(title='APT Atlas')
app.mount('/static', StaticFiles(directory=str(BASE / 'static')), name='static')
templates = Jinja2Templates(directory=str(BASE / 'templates'))


def _sample_state() -> dict:
    sample = json.loads(DATA_FILE.read_text())
    return {
        'active_source': DEFAULT_SOURCE,
        'graphs': {
            DEFAULT_SOURCE: sample,
        },
    }


def load_state() -> dict:
    source = STATE_FILE if STATE_FILE.exists() else DATA_FILE
    if source == DATA_FILE:
        return _sample_state()
    data = json.loads(source.read_text())
    if 'graphs' not in data:
        return {'active_source': DEFAULT_SOURCE, 'graphs': {DEFAULT_SOURCE: data}}
    return data


def ensure_bootstrap_state() -> dict:
    state = load_state()
    if STATE_FILE.exists():
        return state
    bootstrapped = False
    for source in sorted(REPO_ROOTS.keys()):
        paths = discover_repo_indexes(source)
        if not paths:
            continue
        package_lists = []
        for path in paths:
            text = path.read_text(errors='replace')
            package_lists.append(parse_package_records(text, source_name=source))
        merged_packages = merge_package_records(package_lists, source)
        graph_data = build_graph_from_packages(merged_packages, source_name=source, limit=DEFAULT_GRAPH_LIMIT)
        state.setdefault('graphs', {})[source] = graph_data
        bootstrapped = True
    if bootstrapped:
        state['active_source'] = next(iter(state.get('graphs', {DEFAULT_SOURCE: {}})))
        save_state(state)
    return state


def save_state(data: dict) -> None:
    STATE_FILE.write_text(json.dumps(data, indent=2) + '\n')


def load_graph(source_name: Optional[str] = None):
    state = ensure_bootstrap_state()
    source_name = source_name or state.get('active_source') or DEFAULT_SOURCE
    graph = state.get('graphs', {}).get(source_name)
    if graph is None:
        source_name = next(iter(state.get('graphs', {DEFAULT_SOURCE: _sample_state()['graphs'][DEFAULT_SOURCE]})))
        graph = state['graphs'][source_name]
    return source_name, graph, state


def parse_dependency_names(raw: str) -> list[str]:
    if not raw:
        return []
    names = []
    for part in raw.split(','):
        option = part.split('|', 1)[0].strip()
        option = re.sub(r'\s*\(.*?\)', '', option).strip()
        if option:
            names.append(option)
    return names


def collect_dependency_map(fields: dict) -> dict[str, list[str]]:
    return {
        'depends': parse_dependency_names(fields.get('Depends', '')),
        'pre_depends': parse_dependency_names(fields.get('Pre-Depends', '')),
        'recommends': parse_dependency_names(fields.get('Recommends', '')),
        'suggests': parse_dependency_names(fields.get('Suggests', '')),
    }


def build_layout(expanded: list[dict]) -> list[dict]:
    sections = sorted({pkg['section'] for pkg in expanded})
    section_index = {section: idx for idx, section in enumerate(sections)}
    grouped: dict[str, list[dict]] = {section: [] for section in sections}
    for pkg in expanded:
        grouped[pkg['section']].append(pkg)

    nodes = []
    total_sections = max(len(sections), 1)
    column_width = 860 / total_sections
    base_x = 80
    for section in sections:
        pkgs = grouped[section]
        x = base_x + section_index[section] * column_width + column_width / 2
        for idx, pkg in enumerate(pkgs):
            y = 90 + (idx % 16) * 36 + (idx // 16) * 12
            nodes.append(
                {
                    'id': pkg['name'],
                    'label': pkg['name'],
                    'section': pkg['section'],
                    'description': pkg['description'],
                    'version': pkg['version'],
                    'source': pkg['source'],
                    'dependency_counts': {k: len(v) for k, v in pkg.get('dependency_map', {}).items()},
                    'x': round(x, 2),
                    'y': round(y, 2),
                }
            )
    return nodes


def parse_package_records(text: str, source_name: str = 'import') -> list[dict]:
    blocks = [block.strip() for block in text.split('\n\n') if block.strip()]
    packages = []
    for block in blocks:
        fields = {}
        current_key = None
        for line in block.splitlines():
            if line.startswith(' ') and current_key:
                fields[current_key] += ' ' + line.strip()
                continue
            if ': ' not in line:
                continue
            key, value = line.split(': ', 1)
            fields[key] = value
            current_key = key
        if 'Package' not in fields:
            continue
        dep_map = collect_dependency_map(fields)
        packages.append(
            {
                'name': fields['Package'],
                'version': fields.get('Version', ''),
                'section': fields.get('Section', 'unknown'),
                'description': fields.get('Description', ''),
                'depends': dep_map['depends'],
                'dependency_map': dep_map,
                'source': source_name,
            }
        )
    return packages


def build_graph_from_packages(packages: list[dict], source_name: str, limit: int = 300) -> dict:
    package_map = {pkg['name']: pkg for pkg in packages}
    reverse_counts = Counter()
    for pkg in packages:
        for dep_type in ('depends', 'pre_depends', 'recommends'):
            for dep in pkg.get('dependency_map', {}).get(dep_type, []):
                reverse_counts[dep] += 1

    def package_score(pkg: dict) -> tuple:
        dep_map = pkg.get('dependency_map', {})
        strong = len(dep_map.get('depends', [])) + len(dep_map.get('pre_depends', []))
        soft = len(dep_map.get('recommends', []))
        reverse = reverse_counts.get(pkg['name'], 0)
        section_bonus = 1 if pkg.get('section') not in ('unknown', 'misc') else 0
        desc_bonus = 1 if pkg.get('description') else 0
        return (reverse * 10 + strong * 4 + soft + section_bonus + desc_bonus, reverse, strong, pkg['name'])

    ordered = sorted(packages, key=package_score, reverse=True)
    effective_limit = min(limit, len(ordered))
    seed = ordered[:effective_limit]
    selected_names = {pkg['name'] for pkg in seed}
    expanded = list(seed)
    queue = deque(seed)
    expansion_cap = min(len(ordered), max(effective_limit + 600, effective_limit * 4))

    while queue and len(expanded) < expansion_cap:
        pkg = queue.popleft()
        all_deps = []
        for dep_type in ('depends', 'pre_depends', 'recommends'):
            all_deps.extend(pkg['dependency_map'].get(dep_type, []))
        for dep in all_deps:
            if dep in selected_names:
                continue
            dep_pkg = package_map.get(dep)
            if not dep_pkg:
                continue
            expanded.append(dep_pkg)
            selected_names.add(dep)
            queue.append(dep_pkg)
            if len(expanded) >= expansion_cap:
                break

    nodes = build_layout(expanded)

    edges = []
    seen_edges = set()
    for pkg in expanded:
        for dep_type, deps in pkg.get('dependency_map', {}).items():
            for dep in deps:
                if dep in selected_names:
                    edge = (pkg['name'], dep, dep_type)
                    if edge not in seen_edges:
                        seen_edges.add(edge)
                        edges.append({'source': pkg['name'], 'target': dep, 'type': dep_type})

    return {
        'nodes': nodes,
        'edges': edges,
        'meta': {
            'expanded_packages': len(expanded),
            'seed_packages': len(seed),
            'parsed_packages': len(packages),
            'coverage_ratio': round(len(expanded) / max(len(packages), 1), 3),
            'source': source_name,
            'graph_limit': effective_limit,
            'truncated': effective_limit < len(packages),
            'package_records': packages,
        },
    }


def parse_packages_text(text: str, source_name: str = 'import', limit: int = 300) -> dict:
    return build_graph_from_packages(parse_package_records(text, source_name=source_name), source_name=source_name, limit=limit)


def merge_package_records(package_lists: list[list[dict]], source_name: str) -> list[dict]:
    merged = {}
    for packages in package_lists:
        for pkg in packages:
            existing = merged.get(pkg['name'])
            if not existing:
                merged[pkg['name']] = {**pkg, 'source': source_name}
                continue
            if len(pkg.get('description', '')) > len(existing.get('description', '')):
                existing['description'] = pkg.get('description', '')
            if pkg.get('version') and not existing.get('version'):
                existing['version'] = pkg['version']
            if pkg.get('section') and existing.get('section') == 'unknown':
                existing['section'] = pkg['section']
            for dep_type, deps in pkg.get('dependency_map', {}).items():
                current = existing.setdefault('dependency_map', {}).setdefault(dep_type, [])
                for dep in deps:
                    if dep not in current:
                        current.append(dep)
            existing['depends'] = existing.get('dependency_map', {}).get('depends', [])
    return sorted(merged.values(), key=lambda pkg: pkg['name'])


def merge_graphs(graphs: list[dict], source_name: str) -> dict:
    package_lists = []
    for graph in graphs:
        package_lists.append(graph.get('meta', {}).get('package_records', []))
    merged_packages = merge_package_records(package_lists, source_name)
    return build_graph_from_packages(merged_packages, source_name=source_name, limit=len(merged_packages))


@app.get('/', response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse('index.html', {'request': request})


@app.get('/api/health')
def health():
    state = load_state()
    return {
        'ok': True,
        'state_file': str(STATE_FILE if STATE_FILE.exists() else DATA_FILE),
        'sources': sorted(state.get('graphs', {}).keys()),
    }


@app.get('/api/graph')
def graph(q: Optional[str] = None, section: Optional[str] = None, source: Optional[str] = None):
    active_source, data, _state = load_graph(source)
    nodes = data['nodes']
    if q:
        ql = q.lower()
        nodes = [n for n in nodes if ql in n['label'].lower() or ql in n.get('description', '').lower()]
    if section:
        nodes = [n for n in nodes if n.get('section') == section]
    visible = {n['id'] for n in nodes}
    edges = [e for e in data['edges'] if e['source'] in visible and e['target'] in visible]
    return JSONResponse({'nodes': nodes, 'edges': edges, 'source': active_source})


@app.get('/api/package/{package_name}')
def package_detail(package_name: str, source: Optional[str] = None):
    active_source, data, _state = load_graph(source)
    nodes = {node['id']: node for node in data['nodes']}
    node = nodes.get(package_name)
    if not node:
        return JSONResponse({'error': f'Package not found: {package_name}'}, status_code=404)
    outgoing = [edge for edge in data['edges'] if edge['source'] == package_name]
    incoming = [edge for edge in data['edges'] if edge['target'] == package_name]
    return {
        'package': node,
        'depends_on': [
            {'name': edge['target'], 'type': edge.get('type', 'depends')}
            for edge in outgoing
        ],
        'required_by': [
            {'name': edge['source'], 'type': edge.get('type', 'depends')}
            for edge in incoming
        ],
        'source': active_source,
    }


@app.get('/api/summary')
def summary(source: Optional[str] = None):
    active_source, data, state = load_graph(source)
    edge_types = sorted({edge.get('type', 'depends') for edge in data['edges']})
    meta = data.get('meta', {})
    return {
        'packages': len(data['nodes']),
        'dependencies': len(data['edges']),
        'sections': sorted({node.get('section', 'unknown') for node in data['nodes']}),
        'state_file': str(STATE_FILE.name if STATE_FILE.exists() else DATA_FILE.name),
        'sources': sorted(state.get('graphs', {}).keys()),
        'active_source': active_source,
        'edge_types': edge_types,
        'expanded_packages': meta.get('expanded_packages', len(data['nodes'])),
        'seed_packages': meta.get('seed_packages', len(data['nodes'])),
        'parsed_packages': meta.get('parsed_packages', len(data['nodes'])),
        'coverage_ratio': meta.get('coverage_ratio'),
        'graph_limit': meta.get('graph_limit'),
        'truncated': meta.get('truncated', False),
    }


def discover_repo_indexes(source: str) -> list[Path]:
    root = REPO_ROOTS.get(source)
    if not root or not root.exists():
        return []
    preferred = sorted(root.glob('dists/*/main/binary-*/Packages'))
    if preferred:
        return preferred
    fallback = sorted(path for path in root.rglob('Packages') if '/tmp/' not in str(path))
    return fallback


def store_graph(source: str, graph_data: dict) -> dict:
    state = load_state()
    state.setdefault('graphs', {})[source] = graph_data
    state['active_source'] = source
    save_state(state)
    return state


@app.post('/api/import/packages')
async def import_packages(file: UploadFile = File(...), source: str = DEFAULT_SOURCE, limit: int = DEFAULT_GRAPH_LIMIT):
    text = (await file.read()).decode('utf-8', errors='replace')
    graph_data = parse_packages_text(text, source_name=source, limit=limit)
    state = store_graph(source, graph_data)
    return {
        'imported_packages': len(graph_data['nodes']),
        'dependencies': len(graph_data['edges']),
        'source': source,
        'available_sources': sorted(state.get('graphs', {}).keys()),
    }


@app.post('/api/import/repo')
def import_repo(source: str = DEFAULT_SOURCE, limit: int = DEFAULT_GRAPH_LIMIT):
    paths = discover_repo_indexes(source)
    if not paths:
        return JSONResponse({'error': f'No repo indexes found for {source}'}, status_code=404)

    package_lists = []
    for path in paths:
        text = path.read_text(errors='replace')
        package_lists.append(parse_package_records(text, source_name=source))

    merged_packages = merge_package_records(package_lists, source)
    graph_data = build_graph_from_packages(merged_packages, source_name=source, limit=limit)
    state = store_graph(source, graph_data)
    return {
        'imported_packages': len(graph_data['nodes']),
        'dependencies': len(graph_data['edges']),
        'source': source,
        'files_used': [str(path.relative_to(WORKSPACE)) for path in paths],
        'available_sources': sorted(state.get('graphs', {}).keys()),
        'parsed_packages': graph_data.get('meta', {}).get('parsed_packages'),
    }


@app.post('/api/import/all')
def import_all_sources(limit: int = DEFAULT_GRAPH_LIMIT):
    results = {}
    state = load_state()
    for source in sorted(REPO_ROOTS.keys()):
        paths = discover_repo_indexes(source)
        if not paths:
            continue
        package_lists = []
        for path in paths:
            text = path.read_text(errors='replace')
            package_lists.append(parse_package_records(text, source_name=source))
        merged_packages = merge_package_records(package_lists, source)
        graph_data = build_graph_from_packages(merged_packages, source_name=source, limit=limit)
        state.setdefault('graphs', {})[source] = graph_data
        results[source] = {
            'imported_packages': len(graph_data['nodes']),
            'dependencies': len(graph_data['edges']),
            'parsed_packages': graph_data.get('meta', {}).get('parsed_packages'),
            'files_used': [str(path.relative_to(WORKSPACE)) for path in paths],
        }
    if not results:
        return JSONResponse({'error': 'No repo indexes found'}, status_code=404)
    state['active_source'] = next(iter(results))
    save_state(state)
    return {'sources': results, 'active_source': state['active_source']}


@app.get('/api/compare')
def compare():
    state = load_state()
    graphs = state.get('graphs', {})
    debian = graphs.get('debian', {'nodes': []})
    ubuntu = graphs.get('ubuntu', {'nodes': []})

    debian_names = {node['id'] for node in debian.get('nodes', [])}
    ubuntu_names = {node['id'] for node in ubuntu.get('nodes', [])}

    only_debian = sorted(debian_names - ubuntu_names)
    only_ubuntu = sorted(ubuntu_names - debian_names)
    shared = sorted(debian_names & ubuntu_names)

    return {
        'debian_packages': len(debian_names),
        'ubuntu_packages': len(ubuntu_names),
        'shared_packages': len(shared),
        'debian_only': only_debian[:100],
        'ubuntu_only': only_ubuntu[:100],
        'shared_sample': shared[:100],
    }
