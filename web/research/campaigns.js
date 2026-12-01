/* Campaign summaries are kept separate from the measured-curve catalog. */
(() => {
  'use strict';
  const root = document.getElementById('campaigns');
  if (!root) return;
  const el = (tag, text, cls) => {
    const node = document.createElement(tag);
    if (text != null) node.textContent = text;
    if (cls) node.className = cls;
    return node;
  };
  let studies = [];
  let selector;

  function render(study) {
    const previous = root.querySelector('.campaign-detail');
    if (previous) previous.remove();
    if (!study) return;
    const detail = el('article', null, 'campaign-detail');
    detail.append(el('h4', study.title || study.id));
    if (study.status) detail.append(el('p', `Status: ${study.status}`, 'campaign-status'));
    if (study.description) detail.append(el('p', study.description));
    if (study.report && typeof study.report === 'string' && !study.report.startsWith('/') && !study.report.split('/').includes('..') && !study.report.includes(':')) {
      const p = el('p');
      const link = el('a', 'Read the supporting report ↗');
      link.href = `https://github.com/mertgkduman/survey_bp/blob/main/${study.report.split('/').map(encodeURIComponent).join('/')}`;
      link.target = '_blank'; link.rel = 'noopener noreferrer';
      p.append(link); detail.append(p);
    }
    if (typeof study.source === 'string' && !study.source.startsWith('/') && !study.source.split('/').includes('..') && !study.source.includes(':')) {
      const p = el('p'); const link = el('a', 'Source CSV ↗');
      link.href = `https://github.com/mertgkduman/survey_bp/blob/main/${study.source.split('/').map(encodeURIComponent).join('/')}`;
      link.target = '_blank'; link.rel = 'noopener noreferrer'; p.append(link);
      const hash = study.source_sha256 || study.sha256;
      if (hash) p.append(document.createTextNode(` · SHA-256: ${hash}`));
      detail.append(p);
    }
    const columns = Array.isArray(study.columns) ? study.columns.filter(c => c && typeof c.key === 'string') : [];
    const rows = Array.isArray(study.rows) ? study.rows : [];
    if (columns.length && rows.length) {
      const wrap = el('div', null, 'table-wrap campaign-table');
      wrap.tabIndex = 0;
      wrap.setAttribute('role', 'region');
      wrap.setAttribute('aria-label', `${study.title || study.id} evidence table`);
      const table = el('table');
      table.append(el('caption', `${study.title || study.id} — ${rows.length} evidence row${rows.length === 1 ? '' : 's'}`));
      const head = el('thead'); const hr = el('tr');
      for (const col of columns) { const th = el('th', col.label || col.key); th.scope = 'col'; hr.append(th); }
      head.append(hr); table.append(head);
      const body = el('tbody');
      for (const row of rows) {
        const tr = el('tr');
        for (const col of columns) {
          const value = row?.[col.key];
          tr.append(el('td', value == null ? '—' : typeof value === 'object' ? JSON.stringify(value) : String(value)));
        }
        body.append(tr);
      }
      table.append(body); wrap.append(table);
      const tableDetails = el('details', null, 'campaign-raw');
      tableDetails.append(el('summary', `View evidence table (${rows.length} rows)`), wrap);
      detail._tableDetails = tableDetails;
    } else detail.append(el('p', 'No summary rows are available for this study.', 'muted'));
    if (study.chart) drawCharts(detail, study);
    if (columns.length && rows.length) { addCSV(detail, study, columns, rows); detail.append(detail._tableDetails); }
    root.append(detail);
  }

  function addCSV(detail, study, columns, rows) {
    const csvCell = value => {
      const text = value == null ? '' : typeof value === 'object' ? JSON.stringify(value) : String(value);
      // Protect spreadsheet users from formula interpretation of untrusted text.
      const safe = /^[=+@\-]/.test(text) && typeof value !== 'number' ? "'" + text : text;
      return '"' + safe.replace(/"/g, '""') + '"';
    };
    const button = el('button', 'Download table as CSV', 'secondary');
    button.type = 'button';
    button.addEventListener('click', () => {
      const csv = [columns.map(c => csvCell(c.label || c.key)).join(','), ...rows.map(r => columns.map(c => csvCell(r?.[c.key])).join(','))].join('\r\n') + '\r\n';
      const url = URL.createObjectURL(new Blob([csv], {type:'text/csv;charset=utf-8'}));
      const link = document.createElement('a'); link.href = url; link.download = study.id.replace(/[^a-zA-Z0-9_-]/g, '-') + '.csv'; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });
    detail.append(button);
  }

  function drawCharts(detail, study) {
    const spec = study.chart;
    if (!spec || !spec.x_key || !Array.isArray(spec.series)) return;
    const rows = study.rows || [];
    const groups = spec.group_key ? [...new Set(rows.map(r => r[spec.group_key]).filter(v => v != null))] : [''];
    const palette = ['#076e6a', '#a34224', '#444ba0', '#8a5b00', '#a12d70', '#325d35'];
    const ns = 'http://www.w3.org/2000/svg';
    const svgEl = (tag, attrs = {}) => { const n = document.createElementNS(ns, tag); for (const [k,v] of Object.entries(attrs)) n.setAttribute(k, String(v)); return n; };
    const section = el('section', null, 'campaign-charts');
    section.append(el('h4', 'Rate comparisons'));
    if (spec.description) section.append(el('p', spec.description, 'small muted'));
    for (const group of groups) {
      const series = spec.series.map((s, i) => ({...s, color:palette[i % palette.length], points:rows.filter(r => (!spec.group_key || r[spec.group_key] === group) && Object.entries(s.filter || {}).every(([k,v]) => r[k] === v)).map(r => ({x:r[spec.x_key], y:r[s.y_key], low:r[s.low_key], high:r[s.high_key]})).filter(p => typeof p.x === 'number' && Number.isFinite(p.x) && typeof p.y === 'number' && Number.isFinite(p.y)).sort((a,b) => a.x-b.x)})).filter(s => s.points.length);
      const points = series.flatMap(s => s.points);
      if (!points.length) continue;
      let xmin = Math.min(...points.map(p=>p.x)), xmax = Math.max(...points.map(p=>p.x));
      let ymin = Math.min(0,...points.map(p=>p.y), ...points.map(p=>typeof p.low === 'number' ? p.low : p.y)), ymax = Math.max(...points.map(p=>p.y), ...points.map(p=>typeof p.high === 'number' ? p.high : p.y));
      if (xmin === xmax) { xmin -= .5; xmax += .5; } if (ymin === ymax) ymax = ymin + 1;
      const X = n => 82 + 480*(n-xmin)/(xmax-xmin), Y = n => 215 - 170*(n-ymin)/(ymax-ymin);
      const figure = el('figure', null, 'campaign-chart');
      if (group !== '') figure.append(el('h5', String(group)));
      const svg = svgEl('svg', {viewBox:'0 0 600 260', role:'img', 'aria-label':`${group || study.title}: ${spec.y_label || spec.series[0].y_key} versus ${spec.x_label || spec.x_key}. Values are also in the table.`});
      const line = (x1,y1,x2,y2,stroke='#a9bcb8') => svg.append(svgEl('line',{x1,y1,x2,y2,stroke}));
      const text = (x,y,value,anchor='middle') => { const t=svgEl('text',{x,y,'text-anchor':anchor}); t.textContent=value; svg.append(t); };
      for(let i=0;i<=4;i++){ const y=215-i*42.5; line(82,y,562,y,'#dce4e3'); text(72,y+4,(ymin+(ymax-ymin)*i/4).toPrecision(2),'end'); }
      line(82,45,82,215); line(82,215,562,215);
      for(let i=0;i<=4;i++) text(82+i*120,232,(xmin+(xmax-xmin)*i/4).toPrecision(3));
      text(322,252,spec.x_label || spec.x_key); text(82,24,spec.y_label || 'Rate','start');
      for (const s of series) {
        // A single x-coordinate is evidence for a point, not a rate curve.
        if (new Set(s.points.map(p=>p.x)).size > 1) svg.append(svgEl('polyline',{points:s.points.map(p=>`${X(p.x)},${Y(p.y)}`).join(' '),fill:'none',stroke:s.color,'stroke-width':2}));
        for (const p of s.points) {
          if (Number.isFinite(p.low) && Number.isFinite(p.high)) { line(X(p.x),Y(p.low),X(p.x),Y(p.high),s.color); line(X(p.x)-3,Y(p.low),X(p.x)+3,Y(p.low),s.color); line(X(p.x)-3,Y(p.high),X(p.x)+3,Y(p.high),s.color); }
          const circle = svgEl('circle',{cx:X(p.x),cy:Y(p.y),r:4,fill:s.color,tabindex:0});
          const title = svgEl('title'); title.textContent = `${s.label || s.y_key}: ${spec.x_label || spec.x_key} ${p.x}, ${spec.y_label || 'rate'} ${p.y}` + (Number.isFinite(p.low) && Number.isFinite(p.high) ? `, interval ${p.low}–${p.high}` : ''); circle.append(title); svg.append(circle);
        }
      }
      figure.append(svg);
      figure.append(el('p', 'Points show estimates; whiskers show intervals when provided. Exact values are in the evidence table.', 'small muted'));
      const legend = el('figcaption');
      for (const s of series) { const span=el('span',s.label || s.y_key); span.style.borderLeft=`4px solid ${s.color}`; legend.append(span); }
      figure.append(legend); section.append(figure);
    }
    if (section.querySelector('figure')) detail.append(section);
  }

  async function load() {
    root.replaceChildren(el('p', 'Loading campaign studies…'));
    try {
      const response = await fetch('campaigns.json');
      if (!response.ok) throw new Error(`HTTP ${response.status}`);
      const data = await response.json();
      if (data.schema_version !== 1 || !Array.isArray(data.studies)) throw new Error('Unsupported campaign data format');
      studies = data.studies.filter(s => s && typeof s.id === 'string');
      root.replaceChildren();
      if (!studies.length) { root.append(el('p', 'No campaign studies are available yet.', 'muted')); return; }
      root.append(el('p', `${studies.length} campaign studies available.`, 'small muted'));
      const label = el('label', 'Choose a campaign study');
      selector = el('select'); selector.id = 'campaign-select';
      for (const study of studies) { const option = el('option', study.title || study.id); option.value = study.id; selector.append(option); }
      label.append(selector); root.append(label);
      const requested = new URL(location.href).searchParams.get('campaign');
      if (studies.some(s => s.id === requested)) selector.value = requested;
      selector.addEventListener('change', () => {
        const url = new URL(location.href); url.searchParams.set('campaign', selector.value); url.searchParams.delete('paper'); url.hash = 'results';
        history.replaceState(null, '', url);
        render(studies.find(s => s.id === selector.value));
      });
      render(studies.find(s => s.id === selector.value));
    } catch (error) {
      root.replaceChildren();
      root.append(el('p', `Campaign studies could not be loaded: ${error.message}.`, 'error'));
      const retry = el('button', 'Retry loading campaigns', 'secondary'); retry.type = 'button'; retry.addEventListener('click', load); root.append(retry);
    }
  }
  if (new URL(location.href).searchParams.has('campaign')) document.getElementById('campaign-panel').open = true;
  const results = document.getElementById('results');
  let started = false;
  const startWhenVisible = () => { if (!started && !results.hidden) { started = true; observer.disconnect(); load(); } };
  const observer = new MutationObserver(startWhenVisible);
  observer.observe(results, {attributes:true, attributeFilter:['hidden']});
  startWhenVisible();
})();
