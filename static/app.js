let currentGraph = { nodes: [], edges: [] };
let pendingFocusPackage = null;
let atlasViewBox = { x: 0, y: 0, width: 1000, height: 700 };

function currentGraphLimit() {
  return document.getElementById('graphLimitSelect').value;
}

function setImportStatus(message) {
  document.getElementById('importStatus').textContent = message;
}

async function loadJson(url) {
  const res = await fetch(url);
  return res.json();
}

function currentSource() {
  return document.getElementById('datasetSelect').value;
}

async function apiGraph() {
  const q = document.getElementById('searchInput').value.trim();
  const section = document.getElementById('sectionSelect').value;
  const params = new URLSearchParams();
  params.set('source', currentSource());
  if (q) params.set('q', q);
  if (section) params.set('section', section);
  const query = params.toString() ? `?${params.toString()}` : '';
  return loadJson(`/api/graph${query}`);
}

function renderSummary(summary) {
  document.getElementById('summary').innerHTML = `
    <strong>${summary.packages}</strong> packages,
    <strong>${summary.dependencies}</strong> edges,
    seed: ${summary.seed_packages},
    expanded: ${summary.expanded_packages},
    parsed: ${summary.parsed_packages},
    coverage: ${summary.coverage_ratio ?? 'n/a'},
    graph limit: ${summary.graph_limit ?? 'n/a'},
    truncated: ${summary.truncated ? 'yes' : 'no'},
    sections: ${summary.sections.join(', ')},
    edge types: ${summary.edge_types.join(', ') || 'depends'},
    active dataset: ${summary.active_source},
    source file: ${summary.state_file}
  `;

  const datasetSelect = document.getElementById('datasetSelect');
  const activeSource = summary.active_source;
  datasetSelect.innerHTML = '';
  for (const source of summary.sources) {
    const option = document.createElement('option');
    option.value = source;
    option.textContent = source;
    if (source === activeSource) option.selected = true;
    datasetSelect.appendChild(option);
  }

  const sectionSelect = document.getElementById('sectionSelect');
  const current = sectionSelect.value;
  sectionSelect.innerHTML = '<option value="">All sections</option>';
  for (const section of summary.sections) {
    const option = document.createElement('option');
    option.value = section;
    option.textContent = section;
    if (section === current) option.selected = true;
    sectionSelect.appendChild(option);
  }
}

function compareList(items, source) {
  const query = document.getElementById('compareSearchInput')?.value?.trim().toLowerCase() || '';
  const filtered = query ? items.filter(name => name.toLowerCase().includes(query)) : items;
  return filtered.slice(0, 20).map(name => `<li><button class="compare-link" data-package="${name}" data-source="${source}">${name}</button></li>`).join('');
}

function jumpToPackage(pkg, source) {
  document.getElementById('datasetSelect').value = source;
  document.getElementById('searchInput').value = pkg;
  pendingFocusPackage = pkg;
  return reloadGraph();
}

function renderCompare(compare) {
  const el = document.getElementById('compare');
  el.innerHTML = `
    <div class="compare-card">
      <h3>Debian only (${compare.debian_only.length}+)</h3>
      <ul>${compareList(compare.debian_only, 'debian')}</ul>
    </div>
    <div class="compare-card">
      <h3>Shared (${compare.shared_packages})</h3>
      <ul>${compareList(compare.shared_sample, currentSource())}</ul>
    </div>
    <div class="compare-card">
      <h3>Ubuntu only (${compare.ubuntu_only.length}+)</h3>
      <ul>${compareList(compare.ubuntu_only, 'ubuntu')}</ul>
    </div>
  `;

  for (const button of el.querySelectorAll('.compare-link')) {
    button.addEventListener('click', async () => {
      await jumpToPackage(button.dataset.package, button.dataset.source);
    });
  }
}

function renderDependencyLinks(items, targetSource) {
  if (!items.length) return 'Nothing in current graph';
  return items.map(item => `<button class="dependency-link" data-package="${item.name}" data-source="${targetSource}">${item.name} <span>(${item.type})</span></button>`).join('');
}

function enablePanZoom(svg) {
  svg.setAttribute('viewBox', `${atlasViewBox.x} ${atlasViewBox.y} ${atlasViewBox.width} ${atlasViewBox.height}`);
  let drag = null;

  svg.onwheel = (event) => {
    event.preventDefault();
    const scale = event.deltaY > 0 ? 1.12 : 0.9;
    atlasViewBox.width = Math.max(250, Math.min(5000, atlasViewBox.width * scale));
    atlasViewBox.height = Math.max(175, Math.min(3500, atlasViewBox.height * scale));
    svg.setAttribute('viewBox', `${atlasViewBox.x} ${atlasViewBox.y} ${atlasViewBox.width} ${atlasViewBox.height}`);
  };

  svg.onmousedown = (event) => {
    drag = { x: event.clientX, y: event.clientY, startX: atlasViewBox.x, startY: atlasViewBox.y };
    svg.classList.add('is-panning');
  };
  window.onmouseup = () => {
    drag = null;
    svg.classList.remove('is-panning');
  };
  window.onmousemove = (event) => {
    if (!drag) return;
    const dx = (event.clientX - drag.x) * (atlasViewBox.width / svg.clientWidth);
    const dy = (event.clientY - drag.y) * (atlasViewBox.height / svg.clientHeight);
    atlasViewBox.x = drag.startX - dx;
    atlasViewBox.y = drag.startY - dy;
    svg.setAttribute('viewBox', `${atlasViewBox.x} ${atlasViewBox.y} ${atlasViewBox.width} ${atlasViewBox.height}`);
  };
}

function renderGraph(graph) {
  currentGraph = graph;
  const svg = document.getElementById('atlas');
  const details = document.getElementById('details');
  const select = document.getElementById('packageSelect');
  svg.innerHTML = '';
  atlasViewBox = { x: 0, y: 0, width: 1000, height: 700 };
  select.innerHTML = '<option value="">Choose package</option>';

  const nodesById = Object.fromEntries(graph.nodes.map(node => [node.id, node]));

  for (const node of graph.nodes) {
    const option = document.createElement('option');
    option.value = node.id;
    option.textContent = node.label;
    select.appendChild(option);
  }

  for (const edge of graph.edges) {
    const from = nodesById[edge.source];
    const to = nodesById[edge.target];
    if (!from || !to) continue;
    const line = document.createElementNS('http://www.w3.org/2000/svg', 'line');
    line.setAttribute('x1', from.x);
    line.setAttribute('y1', from.y);
    line.setAttribute('x2', to.x);
    line.setAttribute('y2', to.y);
    line.setAttribute('class', 'edge');
    svg.appendChild(line);
  }

  const circles = new Map();

  async function selectNode(node) {
    for (const circle of circles.values()) circle.classList.remove('selected');
    circles.get(node.id)?.classList.add('selected');
    select.value = node.id;
    details.innerHTML = `<h2>${node.label}</h2><p>Loading package details...</p>`;
    const detail = await loadJson(`/api/package/${encodeURIComponent(node.id)}?source=${encodeURIComponent(currentSource())}`);
    details.innerHTML = `
      <h2>${node.label}</h2>
      <p><strong>Section:</strong> ${node.section}</p>
      <p><strong>Version:</strong> ${node.version || 'unknown'}</p>
      <p><strong>Source:</strong> ${node.source || 'sample'}</p>
      <p><strong>Dependency counts:</strong> depends ${node.dependency_counts?.depends || 0}, pre-depends ${node.dependency_counts?.pre_depends || 0}, recommends ${node.dependency_counts?.recommends || 0}, suggests ${node.dependency_counts?.suggests || 0}</p>
      <p>${node.description}</p>
      <div class="detail-group">
        <strong>Depends on</strong>
        <div class="detail-links">${renderDependencyLinks(detail.depends_on || [], currentSource())}</div>
      </div>
      <div class="detail-group">
        <strong>Required by</strong>
        <div class="detail-links">${renderDependencyLinks(detail.required_by || [], currentSource())}</div>
      </div>
    `;

    for (const button of details.querySelectorAll('.dependency-link')) {
      button.addEventListener('click', async () => {
        await jumpToPackage(button.dataset.package, currentSource());
      });
    }
  }

  for (const node of graph.nodes) {
    const circle = document.createElementNS('http://www.w3.org/2000/svg', 'circle');
    circle.setAttribute('cx', node.x);
    circle.setAttribute('cy', node.y);
    circle.setAttribute('r', 18);
    circle.setAttribute('class', 'node');
    circle.addEventListener('click', () => {
      selectNode(node);
    });
    svg.appendChild(circle);
    circles.set(node.id, circle);

    if (graph.nodes.length <= 350) {
      const label = document.createElementNS('http://www.w3.org/2000/svg', 'text');
      label.setAttribute('x', node.x);
      label.setAttribute('y', node.y + 36);
      label.setAttribute('class', 'label');
      label.textContent = node.label;
      svg.appendChild(label);
    }
  }

  select.onchange = () => {
    const node = nodesById[select.value];
    if (node) selectNode(node);
  };

  enablePanZoom(svg);

  if (pendingFocusPackage && nodesById[pendingFocusPackage]) {
    selectNode(nodesById[pendingFocusPackage]);
    pendingFocusPackage = null;
  }
}

async function reloadGraph() {
  const [summary, graph, compare] = await Promise.all([
    loadJson(`/api/summary?source=${encodeURIComponent(currentSource())}`),
    apiGraph(),
    loadJson('/api/compare')
  ]);
  renderSummary(summary);
  renderCompare(compare);
  renderGraph(graph);
}

async function importPackages(event) {
  event.preventDefault();
  const fileInput = document.getElementById('packagesFile');
  if (!fileInput.files.length) return;
  const form = new FormData();
  form.append('file', fileInput.files[0]);
  const source = document.getElementById('sourceSelect').value;
  setImportStatus(`Importing uploaded file into ${source}...`);
  const res = await fetch(`/api/import/packages?source=${encodeURIComponent(source)}&limit=${encodeURIComponent(currentGraphLimit())}`, {
    method: 'POST',
    body: form,
  });
  const result = await res.json();
  setImportStatus(`Imported ${result.imported_packages} packages and ${result.dependencies} edges into ${source}.`);
  document.getElementById('datasetSelect').value = source;
  await reloadGraph();
}

async function importRepoIndexes() {
  const source = document.getElementById('sourceSelect').value;
  setImportStatus(`Importing repo indexes for ${source}...`);
  const res = await fetch(`/api/import/repo?source=${encodeURIComponent(source)}&limit=${encodeURIComponent(currentGraphLimit())}`, {
    method: 'POST'
  });
  const result = await res.json();
  if (!res.ok) {
    setImportStatus(result.error || 'Repo import failed.');
    return;
  }
  setImportStatus(`Imported ${result.imported_packages} packages and ${result.dependencies} edges from ${result.files_used.length} repo indexes into ${source}.`);
  document.getElementById('datasetSelect').value = source;
  await reloadGraph();
}

async function importAllSources() {
  setImportStatus('Importing all configured repo sources...');
  const res = await fetch(`/api/import/all?limit=${encodeURIComponent(currentGraphLimit())}`, {
    method: 'POST'
  });
  const result = await res.json();
  if (!res.ok) {
    setImportStatus(result.error || 'Import all failed.');
    return;
  }
  const sourceNames = Object.keys(result.sources || {});
  setImportStatus(`Imported all sources: ${sourceNames.join(', ')}.`);
  document.getElementById('datasetSelect').value = result.active_source;
  await reloadGraph();
}

function wireControls() {
  document.getElementById('importForm').addEventListener('submit', importPackages);
  document.getElementById('repoImportButton').addEventListener('click', importRepoIndexes);
  document.getElementById('importAllButton').addEventListener('click', importAllSources);
  document.getElementById('searchInput').addEventListener('input', reloadGraph);
  document.getElementById('compareSearchInput').addEventListener('input', reloadGraph);
  document.getElementById('sectionSelect').addEventListener('change', reloadGraph);
  document.getElementById('datasetSelect').addEventListener('change', reloadGraph);
  document.getElementById('graphLimitSelect').addEventListener('change', reloadGraph);
}

async function main() {
  wireControls();
  await reloadGraph();
}

main();
